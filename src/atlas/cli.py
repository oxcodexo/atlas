"""Operator CLI: local user management, worker health, and the model doctor."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import desc, select

from atlas.auth_service import set_user_password
from atlas.backups import BackupError, BackupService
from atlas.config import Settings, get_settings
from atlas.db import Database
from atlas.doctor import DoctorRunner
from atlas.mcp_tokens import McpTokenError, rotate_mcp_token, token_status
from atlas.models import BackupRun, RestoreTest, WorkerHeartbeat
from atlas.scopes import MCP_SCOPES
from atlas.security import Security

DOCTOR_CHECK_LABELS = {
    "chat": "Chat",
    "tool_call": "Tool call",
    "json": "Strict JSON",
    "embedding": "Embeddings",
    "dimension": "Pinned dimension and model",
}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="atlas", description="ATLAS operator commands")
    parser.add_argument("--version", action="version", version="ATLAS 0.1.0")
    subparsers = parser.add_subparsers(dest="command", required=True)

    reset = subparsers.add_parser("user-set-password", help="change the local password")
    reset.add_argument("--username")
    reset.add_argument("--password")

    health = subparsers.add_parser("worker-health", help="probe the worker heartbeat")
    health.add_argument("--max-age", type=float)

    doctor = subparsers.add_parser(
        "doctor",
        help="run the 9Router model doctor (chat, tools, JSON, embeddings)",
        description=(
            "Run the 9Router model doctor: chat, tool calling, strict JSON, "
            "embeddings, and embedding dimension."
        ),
    )
    doctor.add_argument("--json", action="store_true", dest="as_json")

    rotate = subparsers.add_parser(
        "mcp-token-rotate",
        help="issue a new bearer token for one MCP scope or all scopes",
    )
    rotate.add_argument("--scope", choices=(*MCP_SCOPES, "all"), required=True)
    rotate.add_argument(
        "--token",
        help="use a supplied token instead of generating one (single scope only)",
    )

    status = subparsers.add_parser(
        "mcp-token-status",
        help="show which MCP scopes have a token without revealing it",
    )
    status.add_argument("--json", action="store_true", dest="as_json")

    backup_run = subparsers.add_parser(
        "backup-run",
        help="create an encrypted backup now",
    )
    backup_run.add_argument("--trigger", default="manual")
    backup_run.add_argument(
        "--test-restore",
        action="store_true",
        help="also rehearse a restore into a scratch database",
    )

    backup_list = subparsers.add_parser("backup-list", help="list recent backups")
    backup_list.add_argument("--limit", type=int, default=20)
    backup_list.add_argument("--json", action="store_true", dest="as_json")

    backup_restore = subparsers.add_parser(
        "backup-restore",
        help="restore the latest backup (or one backup ID) over the live stack",
    )
    backup_restore.add_argument("--backup-id")
    backup_restore.add_argument(
        "--target",
        type=Path,
        help="root directory for restored configuration (default: ATLAS_BACKUP_CONFIG_ROOT)",
    )
    backup_restore.add_argument("--skip-database", action="store_true")
    backup_restore.add_argument("--skip-files", action="store_true")

    restore_test = subparsers.add_parser(
        "backup-test-restore",
        help="rehearse a restore without touching the live database",
    )
    restore_test.add_argument("--backup-id")

    subparsers.add_parser("version", help="print the version")

    args = parser.parse_args(argv)
    settings = get_settings()

    if args.command == "user-set-password":
        asyncio.run(_reset_password(settings, args.username, args.password))
    elif args.command == "worker-health":
        raise SystemExit(asyncio.run(_worker_health(settings, args.max_age)))
    elif args.command == "doctor":
        raise SystemExit(asyncio.run(run_doctor_cli(settings, as_json=args.as_json)))
    elif args.command == "mcp-token-rotate":
        raise SystemExit(asyncio.run(_rotate_tokens(settings, args.scope, args.token)))
    elif args.command == "mcp-token-status":
        raise SystemExit(asyncio.run(_print_token_status(settings, as_json=args.as_json)))
    elif args.command == "backup-run":
        raise SystemExit(
            asyncio.run(
                _backup_run(
                    settings,
                    trigger=args.trigger,
                    test_restore=args.test_restore,
                )
            )
        )
    elif args.command == "backup-list":
        raise SystemExit(
            asyncio.run(_backup_list(settings, limit=args.limit, as_json=args.as_json))
        )
    elif args.command == "backup-restore":
        raise SystemExit(
            asyncio.run(
                _backup_restore(
                    settings,
                    run_id=args.backup_id,
                    target=args.target,
                    restore_database=not args.skip_database,
                    restore_files=not args.skip_files,
                )
            )
        )
    elif args.command == "backup-test-restore":
        raise SystemExit(asyncio.run(_backup_test_restore(settings, run_id=args.backup_id)))
    elif args.command == "version":
        print(settings.version)


async def _reset_password(settings: Settings, username: str | None, password: str | None) -> None:
    username = username or settings.admin_username
    password = password or _prompt_password()
    db = Database(settings.database_dsn)
    try:
        async with db.session() as session:
            await set_user_password(session, Security(settings), username, password)
        print(f"Password for {username!r} updated; sessions revoked.")
    except Exception as exc:
        print(f"Could not change the password: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    finally:
        await db.dispose()


async def _worker_health(settings: Settings, max_age: float | None) -> int:
    limit = max_age if max_age is not None else settings.worker_stale_seconds
    db = Database(settings.database_dsn)
    try:
        async with db.session() as session:
            heartbeat = await session.scalar(
                select(WorkerHeartbeat).order_by(desc(WorkerHeartbeat.last_seen_at)).limit(1)
            )
    finally:
        await db.dispose()
    if heartbeat is None:
        print("worker heartbeat missing", file=sys.stderr)
        return 1
    age = (datetime.now(UTC) - heartbeat.last_seen_at).total_seconds()
    if age > limit:
        print(f"worker heartbeat stale ({age:.1f}s > {limit:.1f}s)", file=sys.stderr)
        return 1
    print(f"worker healthy ({age:.1f}s)")
    return 0


async def _rotate_tokens(settings: Settings, scope: str, token: str | None) -> int:
    if scope == "all" and token is not None:
        print("--token can only be used with a single scope.", file=sys.stderr)
        return 1
    scopes = MCP_SCOPES if scope == "all" else (scope,)
    db = Database(settings.database_dsn)
    try:
        async with db.session() as session:
            for current in scopes:
                value = await rotate_mcp_token(session, current, token=token)
                print(f"MCP token for {current!r}: {value}")
    except McpTokenError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Could not rotate the MCP token: {exc}", file=sys.stderr)
        return 1
    finally:
        await db.dispose()
    return 0


async def _print_token_status(settings: Settings, *, as_json: bool) -> int:
    db = Database(settings.database_dsn)
    try:
        async with db.session() as session:
            items = await token_status(session)
    finally:
        await db.dispose()

    def serializable(item: dict[str, object]) -> dict[str, object]:
        body = dict(item)
        for key in ("created_at", "rotated_at"):
            moment = body.get(key)
            if isinstance(moment, datetime):
                body[key] = moment.astimezone(UTC).isoformat().replace("+00:00", "Z")
        return body

    rows = [serializable(item) for item in items]
    if as_json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    print("SCOPE       CONFIGURED  ROTATED AT")
    for row in rows:
        print(
            f"{row['scope']!s:<11} "
            f"{'yes' if row['configured'] else 'no':<11}  "
            f"{row['rotated_at'] or '-'}"
        )
    return 0


async def _backup_run(
    settings: Settings,
    *,
    trigger: str,
    test_restore: bool,
) -> int:
    db = Database(settings.database_dsn)
    try:
        service = BackupService(settings, db)
        run = await service.run(trigger=trigger)
        print(json.dumps(_backup_body(run), ensure_ascii=False, indent=2))
        if not test_restore:
            return 0
        test = await service.test_restore()
        print(json.dumps(_restore_test_body(test), ensure_ascii=False, indent=2))
        return 0 if test.status == "succeeded" else 1
    except BackupError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    finally:
        await db.dispose()


async def _backup_list(settings: Settings, *, limit: int, as_json: bool) -> int:
    db = Database(settings.database_dsn)
    try:
        async with db.session() as session:
            rows = list(
                await session.scalars(
                    select(BackupRun).order_by(BackupRun.created_at.desc()).limit(limit)
                )
            )
    finally:
        await db.dispose()
    bodies = [_backup_body(row) for row in rows]
    if as_json:
        print(json.dumps(bodies, ensure_ascii=False, indent=2))
        return 0
    print("CREATED AT                  STATUS     SIZE       SNAPSHOT")
    for body in bodies:
        print(
            f"{body['created_at'] or '-':<27} "
            f"{body['status']:<10} "
            f"{_format_bytes(body['size_bytes']):<10} "
            f"{body['snapshot_id'] or '-'}"
        )
    return 0


async def _backup_restore(
    settings: Settings,
    *,
    run_id: str | None,
    target: Path | None,
    restore_database: bool,
    restore_files: bool,
) -> int:
    db = Database(settings.database_dsn)
    try:
        result = await BackupService(settings, db).restore(
            target_root=target,
            run_id=run_id,
            restore_database=restore_database,
            restore_files=restore_files,
        )
        print(
            json.dumps(
                {
                    "backup_id": str(result.run.id),
                    "snapshot_id": result.run.snapshot_id,
                    "database_restored": result.database_restored,
                    "wiki_restored": result.wiki_restored,
                    "sources_restored": result.sources_restored,
                    "config_restored": result.config_restored,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    except BackupError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    finally:
        await db.dispose()


async def _backup_test_restore(settings: Settings, *, run_id: str | None) -> int:
    db = Database(settings.database_dsn)
    try:
        test = await BackupService(settings, db).test_restore(run_id)
        print(json.dumps(_restore_test_body(test), ensure_ascii=False, indent=2))
        return 0 if test.status == "succeeded" else 1
    except BackupError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    finally:
        await db.dispose()


def _backup_body(run: BackupRun) -> dict[str, Any]:
    return {
        "id": str(run.id),
        "trigger": run.trigger,
        "status": run.status,
        "snapshot_id": run.snapshot_id,
        "size_bytes": run.size_bytes,
        "database_bytes": run.database_bytes,
        "wiki_bytes": run.wiki_bytes,
        "sources_bytes": run.sources_bytes,
        "config_bytes": run.config_bytes,
        "error": run.error,
        "created_at": _iso(run.created_at),
        "finished_at": _iso(run.finished_at),
        "pruned_at": _iso(run.pruned_at),
    }


def _restore_test_body(test: RestoreTest) -> dict[str, Any]:
    return {
        "id": str(test.id),
        "backup_run_id": str(test.backup_run_id) if test.backup_run_id else None,
        "status": test.status,
        "details": test.details or {},
        "error": test.error,
        "duration_ms": test.duration_ms,
        "created_at": _iso(test.created_at),
        "finished_at": _iso(test.finished_at),
    }


def _iso(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _format_bytes(size: int | None) -> str:
    if size is None:
        return "-"
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if value < 1024 or unit == "GiB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GiB"


async def run_doctor_cli(
    settings: Settings,
    *,
    as_json: bool = False,
    http_transport: httpx.AsyncBaseTransport | None = None,
    db: Database | None = None,
) -> int:
    owns_db = db is None
    database = db or Database(settings.database_dsn)
    try:
        result = await DoctorRunner(
            settings,
            database,
            http_transport=http_transport,
        ).run()
    finally:
        if owns_db:
            await database.dispose()

    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        _print_doctor_result(result)
    return 0 if result["run"]["status"] == "passed" else 1


def _print_doctor_result(result: dict[str, Any]) -> None:
    run = result["run"]
    print("ATLAS model doctor")
    print("==================")
    for check in run["checks"]:
        label = DOCTOR_CHECK_LABELS.get(check["key"], check["key"])
        status = "PASS" if check["status"] == "pass" else "FAIL"
        print(f"[{status}] {label} ({check['model']}) — {check['latency_ms']} ms")
        print(f"         {check['message']}")
        if check.get("technical_detail"):
            print(f"         Detail: {check['technical_detail']}")

    pinned = result.get("pinned")
    if pinned is None:
        print("No pinned configuration: the doctor failed.")
    else:
        print(f"Pinned dimension: {pinned['embedding_dimension']}")
        print(f"Pinned models: {pinned['chat_model']} / {pinned['embedding_model']}")
    print(f"Result: {'passed' if run['status'] == 'passed' else 'failed'}")


def _prompt_password() -> str:
    password = getpass.getpass("Password: ")
    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        raise SystemExit("The passwords do not match.")
    if len(password) < 12:
        raise SystemExit("The password must contain at least 12 characters.")
    return password


if __name__ == "__main__":
    main()
