"""Encrypted backups, retention, restore, and restore rehearsals.

The study service stages a PostgreSQL custom-format dump, a Git bundle of the
wiki, a tarball of the source files, and a tarball of the local configuration
into a temporary directory. Restic then encrypts that directory into the local
repository. Backup rows and restore-test rows are the source of truth for the
system page.

Retention follows the documented policy: keep the most recent snapshot in each
of the last seven daily buckets, four weekly buckets, and three monthly
buckets. Restic forget receives the exact snapshot IDs to prune, so a local
policy change cannot silently delete more history than intended.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import subprocess
import tarfile
import tempfile
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.engine import make_url

from atlas.config import Settings
from atlas.db import Database
from atlas.models import BackupRun, RestoreTest, utcnow

logger = logging.getLogger("atlas.backups")

BACKUP_TAG = "atlas-backup"
BACKUP_HOST = "atlas"
BACKUP_JOB_KIND = "system.backup"
MANIFEST_NAME = "manifest.json"
DATABASE_DUMP = "database.dump"
WIKI_BUNDLE = "wiki.bundle"
SOURCES_ARCHIVE = "sources.tar.gz"
CONFIG_ARCHIVE = "config.tar.gz"
CONFIG_SNAPSHOT = "config.json"

CONFIG_KEYS = (
    "app_name",
    "version",
    "environment",
    "public_base_url",
    "chat_model",
    "embedding_model",
    "embedding_dimension",
    "router_url",
    "gateway_url",
    "sandbox_url",
    "source_dir",
    "wiki_dir",
    "ingestion_max_upload_bytes",
    "ingestion_quality_threshold",
    "docling_formula_enrichment",
    "llamaparse_fallback_enabled",
    "backup_keep_daily",
    "backup_keep_weekly",
    "backup_keep_monthly",
)


class BackupError(RuntimeError):
    """A backup or restore could not complete."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""


class CommandRunner(Protocol):
    def run(
        self,
        args: Sequence[str],
        *,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> CommandResult: ...


class SubprocessRunner:
    """Run local commands without a shell, capturing their output."""

    def run(
        self,
        args: Sequence[str],
        *,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> CommandResult:
        completed = subprocess.run(
            list(args),
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return CommandResult(
            returncode=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
        )


@dataclass(frozen=True)
class RestoreResult:
    run: BackupRun
    database_restored: bool
    wiki_restored: bool
    sources_restored: bool
    config_restored: bool


def _as_aware(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        return moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


def select_runs_to_keep(
    runs: Sequence[tuple[str, datetime]],
    *,
    now: datetime,
    keep_daily: int,
    keep_weekly: int,
    keep_monthly: int,
) -> set[str]:
    """Return the IDs kept by the daily, weekly, and monthly buckets.

    Buckets are based on completion time. The newest snapshot in each bucket is
    kept; older snapshots in the same bucket are pruned. A snapshot can be kept
    by more than one policy, so the result is a union.
    """

    candidates = sorted(
        (
            (str(run_id), _as_aware(created))
            for run_id, created in runs
            if _as_aware(created) <= _as_aware(now)
        ),
        key=lambda item: (item[1], item[0]),
        reverse=True,
    )
    keep: set[str] = set()

    def keep_newest(limit: int, key: Any) -> None:
        if limit < 1:
            return
        seen: set[Any] = set()
        for run_id, created in candidates:
            bucket = key(created)
            if bucket in seen:
                continue
            seen.add(bucket)
            keep.add(run_id)
            if len(seen) >= limit:
                return

    keep_newest(keep_daily, lambda moment: moment.date())
    keep_newest(keep_weekly, lambda moment: moment.isocalendar()[:2])
    keep_newest(keep_monthly, lambda moment: (moment.year, moment.month))
    return keep


def _iso(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    return _as_aware(moment).isoformat().replace("+00:00", "Z")


def _file_size(path: Path) -> int:
    return path.stat().st_size if path.is_file() else 0


def _write_tar(archive: Path, entries: Sequence[tuple[Path, str]]) -> int:
    with tarfile.open(archive, "w:gz") as bundle:
        added = 0
        for path, arcname in entries:
            if not path.exists():
                continue
            bundle.add(path, arcname=arcname, recursive=True)
            added += 1
    return added


class BackupService:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        *,
        runner: CommandRunner | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.runner = runner or SubprocessRunner()

    # -- Paths and commands -------------------------------------------------

    @property
    def backup_dir(self) -> Path:
        return Path(self.settings.backup_dir)

    @property
    def repository(self) -> Path:
        return Path(self.settings.restic_repository)

    def _restic_base(self) -> list[str]:
        args = [self.settings.backup_restic, "--repo", str(self.repository)]
        if self.settings.backup_restic_password_file is not None:
            args.extend(["--password-file", str(self.settings.backup_restic_password_file)])
        return args

    def _command_env(self, *, restic: bool = False) -> dict[str, str]:
        env = {**os.environ}
        if self.settings.db_password is not None:
            env["PGPASSWORD"] = self.settings.db_password.get_secret_value()
        if restic and self.settings.backup_restic_password is not None:
            env["RESTIC_PASSWORD"] = self.settings.backup_restic_password.get_secret_value()
        return env

    def _database_url(self, database: str | None = None) -> str:
        url = make_url(self.settings.database_dsn)
        if database is not None:
            url = url.set(database=database)
        # The password is supplied through PGPASSWORD, never on the command line.
        url = url.set(password=None, drivername="postgresql")
        return url.render_as_string(hide_password=False)

    async def _run(
        self,
        args: Sequence[str],
        *,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
        error_code: str,
        error_message: str,
    ) -> CommandResult:
        try:
            result = await asyncio.to_thread(
                self.runner.run,
                args,
                cwd=cwd,
                env=env,
                timeout=self.settings.backup_command_timeout_seconds,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise BackupError(error_code, f"{error_message}: {exc}") from exc
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            detail = self._redact(detail)[:2000]
            raise BackupError(
                error_code,
                f"{error_message}: {detail or f'exit code {result.returncode}'}",
            )
        return result

    def _redact(self, text: str) -> str:
        for secret in (
            self.settings.db_password.get_secret_value()
            if self.settings.db_password is not None
            else "",
            self.settings.backup_restic_password.get_secret_value()
            if self.settings.backup_restic_password is not None
            else "",
        ):
            if secret:
                text = text.replace(secret, "***")
        return text

    # -- Backup -------------------------------------------------------------

    async def run(self, *, trigger: str = "scheduled") -> BackupRun:
        if not self.settings.backup_configured:
            raise BackupError(
                "backup.not_configured",
                "Set ATLAS_BACKUP_RESTIC_PASSWORD or "
                "ATLAS_BACKUP_RESTIC_PASSWORD_FILE before running a backup.",
            )

        run = BackupRun(
            id=uuid.uuid4(),
            trigger=trigger,
            status="running",
            created_at=utcnow(),
        )
        async with self.db.session() as session:
            session.add(run)
            await session.commit()
            await session.refresh(run)

        staging = self.backup_dir / "staging" / str(run.id)
        staging.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            sizes = await self._stage_artifacts(staging)
            snapshot_id = await self._upload(staging)
            finished = utcnow()
            async with self.db.session() as session:
                stored = await session.get(BackupRun, run.id)
                if stored is None:  # pragma: no cover - defensive
                    raise BackupError("backup.missing_row", "The backup row disappeared.")
                stored.status = "succeeded"
                stored.snapshot_id = snapshot_id
                stored.database_bytes = sizes["database"]
                stored.wiki_bytes = sizes["wiki"]
                stored.sources_bytes = sizes["sources"]
                stored.config_bytes = sizes["config"]
                stored.size_bytes = sum(sizes.values())
                stored.finished_at = finished
                stored.error = None
                await session.commit()
                await session.refresh(stored)
                run = stored
            try:
                await self._apply_retention()
            except BackupError:
                # The backup itself succeeded. Retention is retried on the
                # next run; keep the successful snapshot visible.
                logger.exception("backup retention failed")
            logger.info(
                "backup succeeded",
                extra={
                    "kind": BACKUP_JOB_KIND,
                    "duration_ms": int(
                        (finished - _as_aware(run.created_at)).total_seconds() * 1000
                    ),
                },
            )
            return run
        except Exception as exc:
            message = self._redact(f"{type(exc).__name__}: {exc}")[:4000]
            async with self.db.session() as session:
                stored = await session.get(BackupRun, run.id)
                if stored is not None:
                    stored.status = "failed"
                    stored.error = message
                    stored.finished_at = utcnow()
                    await session.commit()
            logger.error("backup failed", extra={"kind": BACKUP_JOB_KIND}, exc_info=exc)
            if isinstance(exc, BackupError):
                raise
            raise BackupError("backup.failed", message) from exc
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    async def _stage_artifacts(self, staging: Path) -> dict[str, int]:
        artifacts = staging / "artifacts"
        artifacts.mkdir(parents=True, exist_ok=True)

        dump = artifacts / DATABASE_DUMP
        await self._run(
            [
                self.settings.backup_pg_dump,
                "--format=custom",
                "--no-owner",
                "--file",
                str(dump),
                "--dbname",
                self._database_url(),
            ],
            env=self._command_env(),
            error_code="backup.database_dump_failed",
            error_message="PostgreSQL dump failed",
        )

        wiki_dir = Path(self.settings.wiki_dir)
        bundle = artifacts / WIKI_BUNDLE
        if not (wiki_dir / ".git").is_dir():
            raise BackupError(
                "backup.wiki_unavailable",
                f"The wiki repository does not exist at {wiki_dir}.",
            )
        await self._run(
            ["git", "bundle", "create", str(bundle), "--all"],
            cwd=wiki_dir,
            error_code="backup.wiki_bundle_failed",
            error_message="Wiki Git bundle failed",
        )

        sources_archive = artifacts / SOURCES_ARCHIVE
        source_dir = Path(self.settings.source_dir)
        await asyncio.to_thread(
            _write_tar,
            sources_archive,
            [(source_dir, "sources")] if source_dir.exists() else [],
        )

        config_archive = artifacts / CONFIG_ARCHIVE
        config_entries: list[tuple[Path, str]] = []
        config_root = Path(self.settings.backup_config_root)
        for relative in self.settings.backup_config_path_list:
            path = config_root / relative
            config_entries.append((path, relative))
        for relative in self.settings.backup_config_dir_list:
            path = config_root / relative
            config_entries.append((path, relative))
        config_count = await asyncio.to_thread(_write_tar, config_archive, config_entries)
        if config_count == 0:
            await asyncio.to_thread(_write_tar, config_archive, [])

        config_snapshot = {
            key: _json_value(getattr(self.settings, key))
            for key in CONFIG_KEYS
            if hasattr(self.settings, key)
        }
        (artifacts / CONFIG_SNAPSHOT).write_text(
            json.dumps(config_snapshot, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

        sizes = {
            "database": _file_size(dump),
            "wiki": _file_size(bundle),
            "sources": _file_size(sources_archive),
            "config": _file_size(config_archive) + _file_size(artifacts / CONFIG_SNAPSHOT),
        }
        manifest = {
            "format": 1,
            "id": staging.name,
            "created_at": _iso(utcnow()),
            "app_version": self.settings.version,
            "artifacts": {
                DATABASE_DUMP: sizes["database"],
                WIKI_BUNDLE: sizes["wiki"],
                SOURCES_ARCHIVE: sizes["sources"],
                CONFIG_ARCHIVE: _file_size(config_archive),
                CONFIG_SNAPSHOT: _file_size(artifacts / CONFIG_SNAPSHOT),
            },
        }
        (artifacts / MANIFEST_NAME).write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return sizes

    async def _ensure_repository(self) -> None:
        if (self.repository / "config").is_file():
            return
        self.repository.mkdir(parents=True, exist_ok=True)
        await self._run(
            [*self._restic_base(), "init"],
            env=self._command_env(restic=True),
            error_code="backup.restic_init_failed",
            error_message="Restic repository initialisation failed",
        )

    async def _upload(self, staging: Path) -> str:
        await self._ensure_repository()
        result = await self._run(
            [
                *self._restic_base(),
                "backup",
                "artifacts",
                "--tag",
                BACKUP_TAG,
                "--host",
                BACKUP_HOST,
                "--json",
            ],
            cwd=staging,
            env=self._command_env(restic=True),
            error_code="backup.restic_failed",
            error_message="Restic backup failed",
        )
        snapshot_id = _snapshot_id(result.stdout)
        if snapshot_id is None:
            raise BackupError(
                "backup.snapshot_missing",
                "Restic completed without reporting a snapshot ID.",
            )
        return snapshot_id

    async def _apply_retention(self) -> None:
        async with self.db.session() as session:
            rows = list(
                await session.scalars(
                    select(BackupRun)
                    .where(
                        BackupRun.status == "succeeded",
                        BackupRun.snapshot_id.is_not(None),
                        BackupRun.pruned_at.is_(None),
                    )
                    .order_by(BackupRun.created_at.desc())
                )
            )
            keep = select_runs_to_keep(
                [(str(row.id), row.finished_at or row.created_at) for row in rows],
                now=utcnow(),
                keep_daily=self.settings.backup_keep_daily,
                keep_weekly=self.settings.backup_keep_weekly,
                keep_monthly=self.settings.backup_keep_monthly,
            )
            expired = [
                row for row in rows if str(row.id) not in keep and row.snapshot_id is not None
            ]
            if not expired:
                return
            snapshot_ids = [str(row.snapshot_id) for row in expired]
            await self._run(
                [*self._restic_base(), "forget", *snapshot_ids, "--prune"],
                env=self._command_env(restic=True),
                error_code="backup.retention_failed",
                error_message="Restic retention failed",
            )
            pruned_at = utcnow()
            for row in expired:
                row.pruned_at = pruned_at
            await session.commit()

    # -- Restore ------------------------------------------------------------

    async def latest_successful(self, run_id: str | None = None) -> BackupRun | None:
        async with self.db.session() as session:
            if run_id is not None:
                try:
                    parsed = uuid.UUID(str(run_id))
                except ValueError as exc:
                    raise BackupError("restore.invalid_id", "The backup ID is invalid.") from exc
                run = await session.get(BackupRun, parsed)
                if run is None:
                    raise BackupError("restore.not_found", "The backup does not exist.")
                if run.status != "succeeded" or run.snapshot_id is None:
                    raise BackupError(
                        "restore.unusable",
                        "Only a successful backup with a snapshot can be restored.",
                    )
                if run.pruned_at is not None:
                    raise BackupError(
                        "restore.pruned",
                        "This backup was pruned by the retention policy.",
                    )
                return run
            return await session.scalar(
                select(BackupRun)
                .where(
                    BackupRun.status == "succeeded",
                    BackupRun.snapshot_id.is_not(None),
                    BackupRun.pruned_at.is_(None),
                )
                .order_by(BackupRun.finished_at.desc(), BackupRun.created_at.desc())
                .limit(1)
            )

    async def _restore_snapshot(self, run: BackupRun, target: Path) -> Path:
        if run.snapshot_id is None:
            raise BackupError("restore.no_snapshot", "This backup has no snapshot ID.")
        target.mkdir(parents=True, exist_ok=True)
        await self._run(
            [
                *self._restic_base(),
                "restore",
                str(run.snapshot_id),
                "--target",
                str(target),
            ],
            env=self._command_env(restic=True),
            error_code="restore.restic_failed",
            error_message="Restic restore failed",
        )
        artifacts = target / "artifacts"
        if not artifacts.is_dir():
            raise BackupError(
                "restore.artifacts_missing",
                "The restored snapshot does not contain the expected artifacts.",
            )
        return artifacts

    async def restore(
        self,
        *,
        target_root: Path | None = None,
        run_id: str | None = None,
        restore_database: bool = True,
        restore_files: bool = True,
    ) -> RestoreResult:
        run = await self.latest_successful(run_id)
        if run is None:
            raise BackupError("restore.none", "No successful backup is available.")
        target_root = Path(target_root or (self.backup_dir / "restored-config"))
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix="atlas-restore-", dir=self.backup_dir))
        database_restored = False
        wiki_restored = False
        sources_restored = False
        config_restored = False
        try:
            artifacts = await self._restore_snapshot(run, staging)
            dump = artifacts / DATABASE_DUMP
            if restore_database:
                await self._run(
                    [
                        self.settings.backup_pg_restore,
                        "--clean",
                        "--if-exists",
                        "--no-owner",
                        "--dbname",
                        self._database_url(),
                        str(dump),
                    ],
                    env=self._command_env(),
                    error_code="restore.database_failed",
                    error_message="PostgreSQL restore failed",
                )
                database_restored = True

            if restore_files:
                bundle = artifacts / WIKI_BUNDLE
                wiki_dir = Path(self.settings.wiki_dir)
                staging_wiki = staging / "wiki"
                await self._run(
                    ["git", "clone", "--quiet", str(bundle), str(staging_wiki)],
                    error_code="restore.wiki_failed",
                    error_message="Wiki restore failed",
                )
                self._replace_directory(staging_wiki, wiki_dir)
                await self._run(
                    ["git", "config", "commit.gpgsign", "false"],
                    cwd=wiki_dir,
                    error_code="restore.wiki_config_failed",
                    error_message="Wiki restore configuration failed",
                )
                wiki_restored = True

                sources_dir = Path(self.settings.source_dir)
                staging_sources = staging / "sources"
                staging_sources.mkdir()
                self._extract(artifacts / SOURCES_ARCHIVE, staging_sources)
                self._replace_directory(staging_sources / "sources", sources_dir)
                sources_restored = True

                config_root = Path(target_root)
                config_root.mkdir(parents=True, exist_ok=True)
                self._extract(artifacts / CONFIG_ARCHIVE, config_root)
                config_restored = True

            return RestoreResult(
                run=run,
                database_restored=database_restored,
                wiki_restored=wiki_restored,
                sources_restored=sources_restored,
                config_restored=config_restored,
            )
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def _replace_directory(self, source: Path, destination: Path) -> None:
        if not source.exists():
            raise BackupError(
                "restore.missing_directory",
                f"The restored snapshot has no directory for {destination}.",
            )
        if destination.exists():
            shutil.rmtree(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(destination))

    def _extract(self, archive: Path, destination: Path) -> None:
        try:
            with tarfile.open(archive, "r:gz") as bundle:
                bundle.extractall(destination, filter="data")
        except (OSError, tarfile.TarError) as exc:
            raise BackupError(
                "restore.archive_failed",
                f"The restored archive {archive.name} could not be extracted: {exc}",
            ) from exc

    # -- Restore rehearsal --------------------------------------------------

    async def test_restore(self, run_id: str | None = None) -> RestoreTest:
        run = await self.latest_successful(run_id)
        if run is None:
            raise BackupError("restore.none", "No successful backup is available.")
        started = utcnow()
        record = RestoreTest(
            id=uuid.uuid4(),
            backup_run_id=run.id,
            status="running",
            details={},
            created_at=started,
        )
        async with self.db.session() as session:
            session.add(record)
            await session.commit()
            await session.refresh(record)

        self.backup_dir.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix="atlas-restore-test-", dir=self.backup_dir))
        scratch_database: str | None = None
        details: dict[str, Any] = {}
        try:
            artifacts = await self._restore_snapshot(run, staging)
            dump = artifacts / DATABASE_DUMP
            await self._run(
                [self.settings.backup_pg_restore, "--list", str(dump)],
                env=self._command_env(),
                error_code="restore.dump_invalid",
                error_message="The database dump cannot be read",
            )
            details["database_dump_bytes"] = _file_size(dump)

            if self.settings.backup_restore_test_database:
                scratch_database = f"atlas_restore_{uuid.uuid4().hex[:12]}"
                await self._create_database(scratch_database)
                await self._restore_scratch_database(scratch_database, dump)
                details["database_rows"] = await self._count_restored_rows(scratch_database)
                details["database"] = True

            bundle = artifacts / WIKI_BUNDLE
            refs = await self._run(
                ["git", "bundle", "list-heads", str(bundle)],
                error_code="restore.wiki_invalid",
                error_message="The wiki bundle cannot be read",
            )
            details["wiki_refs"] = len([line for line in refs.stdout.splitlines() if line.strip()])

            sources = self._list_archive(artifacts / SOURCES_ARCHIVE)
            configs = self._list_archive(artifacts / CONFIG_ARCHIVE)
            details["sources_entries"] = len(sources)
            details["config_entries"] = len(configs)

            finished = utcnow()
            async with self.db.session() as session:
                stored = await session.get(RestoreTest, record.id)
                if stored is None:  # pragma: no cover - defensive
                    raise BackupError("restore.missing_row", "The restore test row disappeared.")
                stored.status = "succeeded"
                stored.details = details
                stored.finished_at = finished
                stored.duration_ms = int(
                    (finished - _as_aware(stored.created_at)).total_seconds() * 1000
                )
                await session.commit()
                await session.refresh(stored)
                record = stored
            return record
        except Exception as exc:
            message = self._redact(f"{type(exc).__name__}: {exc}")[:4000]
            async with self.db.session() as session:
                stored = await session.get(RestoreTest, record.id)
                if stored is not None:
                    stored.status = "failed"
                    stored.details = details
                    stored.error = message
                    stored.finished_at = utcnow()
                    stored.duration_ms = int(
                        (stored.finished_at - _as_aware(stored.created_at)).total_seconds() * 1000
                    )
                    await session.commit()
            logger.error("restore test failed", exc_info=exc)
            if isinstance(exc, BackupError):
                raise
            raise BackupError("restore.test_failed", message) from exc
        finally:
            if scratch_database is not None:
                await self._drop_database(scratch_database)
            shutil.rmtree(staging, ignore_errors=True)

    async def _create_database(self, name: str) -> None:
        await self._run(
            [
                self.settings.backup_psql,
                self._database_url("postgres"),
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                f'CREATE DATABASE "{name}"',
            ],
            env=self._command_env(),
            error_code="restore.scratch_create_failed",
            error_message="The restore-test database could not be created",
        )

    async def _restore_scratch_database(self, name: str, dump: Path) -> None:
        await self._run(
            [
                self.settings.backup_pg_restore,
                "--no-owner",
                "--dbname",
                self._database_url(name),
                str(dump),
            ],
            env=self._command_env(),
            error_code="restore.scratch_restore_failed",
            error_message="The database dump could not be restored into the scratch database",
        )

    async def _count_restored_rows(self, name: str) -> int:
        result = await self._run(
            [
                self.settings.backup_psql,
                self._database_url(name),
                "-tAc",
                "SELECT (SELECT count(*) FROM sources) "
                "+ (SELECT count(*) FROM wiki_pages) "
                "+ (SELECT count(*) FROM users)",
            ],
            env=self._command_env(),
            error_code="restore.scratch_query_failed",
            error_message="The restored scratch database could not be queried",
        )
        try:
            return int(result.stdout.strip().splitlines()[0])
        except (ValueError, IndexError) as exc:
            raise BackupError(
                "restore.scratch_query_failed",
                "The restored scratch database returned an unexpected result.",
            ) from exc

    async def _drop_database(self, name: str) -> None:
        try:
            await self._run(
                [
                    self.settings.backup_psql,
                    self._database_url("postgres"),
                    "-v",
                    "ON_ERROR_STOP=1",
                    "-c",
                    f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)',
                ],
                env=self._command_env(),
                error_code="restore.scratch_drop_failed",
                error_message="The restore-test database could not be dropped",
            )
        except BackupError:
            logger.exception("restore-test database cleanup failed")

    def _list_archive(self, archive: Path) -> list[str]:
        try:
            with tarfile.open(archive, "r:gz") as bundle:
                return bundle.getnames()
        except (OSError, tarfile.TarError) as exc:
            raise BackupError(
                "restore.archive_invalid",
                f"The archive {archive.name} cannot be read: {exc}",
            ) from exc


def _json_value(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, datetime):
        return _iso(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, list | tuple):
        return [_json_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    return str(value)


def _snapshot_id(stdout: str) -> str | None:
    snapshot: str | None = None
    for line in stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            value = payload.get("snapshot_id")
            if isinstance(value, str) and value:
                snapshot = value
    return snapshot


def backup_due(
    last_finished: datetime | None,
    *,
    now: datetime,
    interval_hours: float,
) -> bool:
    if last_finished is None:
        return True
    return _as_aware(last_finished) <= now - timedelta(hours=interval_hours)


__all__ = [
    "BACKUP_JOB_KIND",
    "BackupError",
    "BackupService",
    "CommandResult",
    "CommandRunner",
    "RestoreResult",
    "SubprocessRunner",
    "backup_due",
    "select_runs_to_keep",
]
