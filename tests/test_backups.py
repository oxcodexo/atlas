from __future__ import annotations

import json
import os
import shutil
import subprocess
import tarfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import SecretStr
from sqlalchemy import select

from atlas.backups import (
    BackupError,
    BackupService,
    CommandResult,
    SubprocessRunner,
    select_runs_to_keep,
)
from atlas.config import Settings
from atlas.db import Database
from atlas.models import BackupRun, RestoreTest
from tests.test_sources import authenticate

BACKUP_SETTING_FIELDS = (
    "wiki_dir",
    "source_dir",
    "backup_dir",
    "backup_restic_repository",
    "backup_restic_password",
    "backup_restic_password_file",
    "backup_config_root",
    "backup_config_paths",
    "backup_config_dirs",
    "backup_keep_daily",
    "backup_keep_weekly",
    "backup_keep_monthly",
    "backup_restore_test_database",
)


@pytest.fixture(autouse=True)
def restore_backup_settings(settings: Settings):
    original = {field: getattr(settings, field) for field in BACKUP_SETTING_FIELDS}
    yield
    for field, value in original.items():
        setattr(settings, field, value)


class FakeBackupRunner:
    """Emulates pg_dump, pg_restore, psql, and restic locally.

    Git commands are delegated to the real executable so the wiki bundle and
    clone paths are exercised for real.
    """

    def __init__(self, repository: Path) -> None:
        self.repository = repository
        self.calls: list[dict[str, object]] = []
        self.snapshots = 0
        self.fail_pg_restore = False
        self.pg_restore_failures = 0

    def run(
        self,
        args,
        *,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> CommandResult:
        arguments = [str(value) for value in args]
        self.calls.append({"args": arguments, "cwd": cwd, "env": env})
        name = Path(arguments[0]).name
        if name == "pg_dump":
            target = Path(arguments[arguments.index("--file") + 1])
            target.write_bytes(b"PGDMP fake dump")
            return CommandResult(0)
        if name == "pg_restore":
            if "--list" in arguments:
                return CommandResult(0, "archive listing\n")
            if self.fail_pg_restore:
                self.pg_restore_failures += 1
                return CommandResult(1, "", "pg_restore: simulated failure")
            return CommandResult(0)
        if name == "psql":
            if "-tAc" in arguments:
                return CommandResult(0, "1\n")
            return CommandResult(0)
        if name == "restic":
            return self._restic(arguments, cwd)
        return SubprocessRunner().run(args, cwd=cwd, env=env, timeout=timeout)

    def _restic(self, arguments: list[str], cwd: Path | None) -> CommandResult:
        action_index = next(
            index
            for index, value in enumerate(arguments)
            if value in {"init", "backup", "restore", "forget"}
        )
        action = arguments[action_index]
        if action == "init":
            self.repository.mkdir(parents=True, exist_ok=True)
            (self.repository / "config").write_text("fake repository\n")
            return CommandResult(0)
        if action == "backup":
            assert cwd is not None
            source = cwd / arguments[action_index + 1]
            self.snapshots += 1
            snapshot_id = f"snap-{self.snapshots}"
            destination = self.repository / "snapshots" / snapshot_id / "artifacts"
            shutil.copytree(source, destination)
            return CommandResult(
                0,
                json.dumps({"message_type": "summary", "snapshot_id": snapshot_id}) + "\n",
            )
        if action == "restore":
            snapshot_id = arguments[action_index + 1]
            target = Path(arguments[arguments.index("--target") + 1])
            source = self.repository / "snapshots" / snapshot_id / "artifacts"
            shutil.copytree(source, target / "artifacts")
            return CommandResult(0)
        return CommandResult(0)

    def commands(self, action: str) -> list[list[str]]:
        return [
            call["args"]  # type: ignore[return-value]
            for call in self.calls
            if action in call["args"]  # type: ignore[operator]
        ]


def git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )


def init_wiki(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "commit.gpgsign", "false")
    page = path / "ada" / "index.md"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text("# ADA\n\nRecursion notes.\n", encoding="utf-8")
    git(path, "add", "-A")
    subprocess.run(
        ["git", "commit", "-q", "-m", "initial wiki"],
        cwd=path,
        check=True,
        capture_output=True,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "student",
            "GIT_AUTHOR_EMAIL": "student@atlas.local",
            "GIT_COMMITTER_NAME": "student",
            "GIT_COMMITTER_EMAIL": "student@atlas.local",
        },
    )


def configure_backup(settings: Settings, tmp_path: Path) -> None:
    settings.wiki_dir = tmp_path / "wiki"
    settings.source_dir = tmp_path / "sources"
    settings.backup_dir = tmp_path / "backups"
    settings.backup_restic_repository = tmp_path / "backups" / "restic"
    settings.backup_restic_password = SecretStr("restic-test-password")
    settings.backup_restic_password_file = None
    settings.backup_config_root = tmp_path / "config"
    settings.backup_config_paths = ".env,compose.yaml"
    settings.backup_config_dirs = "scripts"
    settings.backup_keep_daily = 7
    settings.backup_keep_weekly = 4
    settings.backup_keep_monthly = 3
    settings.backup_restore_test_database = True


def seed_inputs(settings: Settings) -> None:
    init_wiki(settings.wiki_dir)
    settings.source_dir.mkdir(parents=True, exist_ok=True)
    (settings.source_dir / "ada.pdf").write_bytes(b"%PDF fake")
    config_root = settings.backup_config_root
    config_root.mkdir(parents=True, exist_ok=True)
    (config_root / ".env").write_text("ATLAS_CHAT_MODEL=test\n", encoding="utf-8")
    (config_root / "compose.yaml").write_text("services: {}\n", encoding="utf-8")


def test_retention_keeps_newest_daily_weekly_and_monthly_buckets() -> None:
    now = datetime(2026, 12, 14, 3, 0, tzinfo=UTC)
    runs: list[tuple[str, datetime]] = []
    # Fourteen consecutive days, with a second run on the current day.
    for offset in range(14):
        day = now - timedelta(days=offset)
        runs.append((f"day-{offset}", day))
        if offset == 0:
            runs.append(("day-0-repeat", day - timedelta(minutes=30)))
    # Older monthly history.
    for offset in (40, 70):
        runs.append((f"month-{offset}", now - timedelta(days=offset)))

    keep = select_runs_to_keep(
        runs,
        now=now,
        keep_daily=7,
        keep_weekly=4,
        keep_monthly=3,
    )

    assert "day-0" in keep
    assert "day-0-repeat" not in keep
    for offset in range(1, 7):
        assert f"day-{offset}" in keep
    # The monthly policy keeps one snapshot in each of three calendar months.
    assert "month-40" in keep
    assert "month-70" in keep
    assert len(keep) == 7 + 1 + 2


async def test_backup_creates_dump_bundle_and_encrypted_archive(
    settings: Settings,
    database: Database,
    tmp_path: Path,
) -> None:
    configure_backup(settings, tmp_path)
    seed_inputs(settings)
    runner = FakeBackupRunner(settings.restic_repository)
    service = BackupService(settings, database, runner=runner)

    run = await service.run(trigger="manual")

    assert run.status == "succeeded"
    assert run.trigger == "manual"
    assert run.snapshot_id == "snap-1"
    assert run.size_bytes is not None and run.size_bytes > 0
    assert run.finished_at is not None

    stored = settings.restic_repository / "snapshots" / "snap-1" / "artifacts"
    assert (stored / "database.dump").read_bytes() == b"PGDMP fake dump"
    assert (stored / "wiki.bundle").is_file()
    assert (stored / "manifest.json").is_file()

    with tarfile.open(stored / "sources.tar.gz", "r:gz") as archive:
        names = archive.getnames()
    assert "sources/ada.pdf" in names

    with tarfile.open(stored / "config.tar.gz", "r:gz") as archive:
        config_names = archive.getnames()
    assert ".env" in config_names
    assert "compose.yaml" in config_names

    dump_commands = runner.commands("--format=custom")
    assert len(dump_commands) == 1
    assert "restic-test-password" not in " ".join(dump_commands[0])
    assert "--password" not in " ".join(dump_commands[0])

    backup_commands = runner.commands("backup")
    assert backup_commands
    assert backup_commands[0][0].endswith("restic")


async def test_backup_retention_forgets_expired_snapshots(
    settings: Settings,
    database: Database,
    tmp_path: Path,
) -> None:
    configure_backup(settings, tmp_path)
    # A small policy keeps the integration test focused on the restic forget
    # call; bucket selection itself has its own unit test above.
    settings.backup_keep_daily = 1
    settings.backup_keep_weekly = 1
    settings.backup_keep_monthly = 1
    seed_inputs(settings)
    runner = FakeBackupRunner(settings.restic_repository)
    service = BackupService(settings, database, runner=runner)

    old = await service.run()
    async with database.session() as session:
        stored = await session.get(BackupRun, old.id)
        assert stored is not None
        stored.created_at = datetime.now(UTC) - timedelta(days=400)
        stored.finished_at = datetime.now(UTC) - timedelta(days=400)
        for index in range(7):
            session.add(
                BackupRun(
                    status="succeeded",
                    snapshot_id=f"historical-{index}",
                    created_at=datetime.now(UTC) - timedelta(days=399 - index),
                    finished_at=datetime.now(UTC) - timedelta(days=399 - index),
                )
            )
        await session.commit()

    await service.run()

    forget = runner.commands("forget")
    assert forget
    forgotten = set(forget[0])
    assert str(old.snapshot_id) in forgotten


async def test_restore_rebuilds_database_wiki_sources_and_config(
    settings: Settings,
    database: Database,
    tmp_path: Path,
) -> None:
    configure_backup(settings, tmp_path)
    seed_inputs(settings)
    runner = FakeBackupRunner(settings.restic_repository)
    service = BackupService(settings, database, runner=runner)
    await service.run()

    # Simulate the loss of the working tree.
    shutil.rmtree(settings.wiki_dir)
    shutil.rmtree(settings.source_dir)
    (settings.backup_config_root / ".env").write_text("lost\n", encoding="utf-8")

    result = await service.restore(target_root=settings.backup_config_root)

    assert result.database_restored is True
    assert result.wiki_restored is True
    assert result.sources_restored is True
    assert result.config_restored is True
    assert (settings.wiki_dir / "ada" / "index.md").is_file()
    assert (settings.source_dir / "ada.pdf").read_bytes() == b"%PDF fake"
    assert "ATLAS_CHAT_MODEL=test" in (settings.backup_config_root / ".env").read_text(
        encoding="utf-8"
    )
    assert any("--clean" in command for command in runner.commands("pg_restore"))


async def test_restore_rehearsal_records_success_without_touching_live_data(
    settings: Settings,
    database: Database,
    tmp_path: Path,
) -> None:
    configure_backup(settings, tmp_path)
    seed_inputs(settings)
    runner = FakeBackupRunner(settings.restic_repository)
    service = BackupService(settings, database, runner=runner)
    run = await service.run()

    test = await service.test_restore()

    assert test.status == "succeeded"
    assert test.backup_run_id == run.id
    assert test.details["database_rows"] == 1
    assert test.details["wiki_refs"] >= 1
    assert test.details["sources_entries"] >= 1
    assert test.details["config_entries"] >= 1
    assert any("CREATE DATABASE" in " ".join(command) for command in runner.commands("psql"))
    assert any("DROP DATABASE" in " ".join(command) for command in runner.commands("psql"))


async def test_restore_rehearsal_failure_is_recorded(
    settings: Settings,
    database: Database,
    tmp_path: Path,
) -> None:
    configure_backup(settings, tmp_path)
    seed_inputs(settings)
    runner = FakeBackupRunner(settings.restic_repository)
    service = BackupService(settings, database, runner=runner)
    await service.run()
    runner.fail_pg_restore = True

    with pytest.raises(BackupError):
        await service.test_restore()

    async with database.session() as session:
        tests = list(await session.scalars(select(RestoreTest)))
    assert len(tests) == 1
    assert tests[0].status == "failed"
    assert tests[0].error is not None


async def test_system_backups_endpoint_reports_latest_and_restore_test(
    client,
    login,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    async with database.session() as session:
        run = BackupRun(
            status="succeeded",
            snapshot_id="snap-api",
            size_bytes=4096,
            finished_at=datetime.now(UTC),
        )
        session.add(run)
        await session.flush()
        session.add(
            RestoreTest(
                backup_run_id=run.id,
                status="succeeded",
                details={"database_rows": 3},
                finished_at=datetime.now(UTC),
            )
        )
        await session.commit()

    response = await client.get("/api/system/backups", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["latest"]["snapshot_id"] == "snap-api"
    assert body["latest"]["size_bytes"] == 4096
    assert body["last_restore_test"]["status"] == "succeeded"

    async with database.session() as session:
        session.add(
            RestoreTest(
                backup_run_id=run.id,
                status="failed",
                details={"database": False},
                error="scratch restore failed",
                created_at=datetime.now(UTC) + timedelta(seconds=1),
                finished_at=datetime.now(UTC) + timedelta(seconds=2),
            )
        )
        await session.commit()

    body = (await client.get("/api/system/backups", headers=headers)).json()
    assert body["last_restore_test"]["status"] == "failed"
    assert body["last_restore_test"]["error"] == "scratch restore failed"
    assert body["last_successful_restore_test"]["status"] == "succeeded"


def test_restore_script_rebuilds_the_stack_and_restores_the_latest_backup(
    tmp_path: Path,
) -> None:
    project_root = Path(__file__).resolve().parents[1]
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker_log = tmp_path / "docker.log"
    fake_docker = bin_dir / "docker"
    fake_docker.write_text(
        '#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> "$DOCKER_LOG"\nexit 0\n',
        encoding="utf-8",
    )
    fake_docker.chmod(0o755)
    config_target = tmp_path / "restored-config"

    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "DOCKER_LOG": str(docker_log),
        "ATLAS_RESTORE_CONFIG_TARGET": str(config_target),
    }
    completed = subprocess.run(
        ["bash", "scripts/restore.sh", "--skip-files"],
        cwd=project_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    calls = docker_log.read_text(encoding="utf-8").splitlines()
    assert calls[0] == "compose down --remove-orphans"
    assert calls[1] == "compose up -d --wait db"
    assert calls[2].startswith("compose run --rm --no-deps --user root -v ")
    assert calls[2].endswith(
        "study atlas backup-restore --skip-files --target /app/restored-config"
    )
    assert f"{config_target}:/app/restored-config" in calls[2]
    assert calls[3] == "compose up -d"
    assert config_target.is_dir()
