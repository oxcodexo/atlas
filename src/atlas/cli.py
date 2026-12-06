"""Operator CLI: local user management, worker health, and the model doctor."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import sys
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import desc, select

from atlas.auth_service import set_user_password
from atlas.config import Settings, get_settings
from atlas.db import Database
from atlas.doctor import DoctorRunner
from atlas.models import WorkerHeartbeat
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

    subparsers.add_parser("version", help="print the version")

    args = parser.parse_args(argv)
    settings = get_settings()

    if args.command == "user-set-password":
        asyncio.run(_reset_password(settings, args.username, args.password))
    elif args.command == "worker-health":
        raise SystemExit(asyncio.run(_worker_health(settings, args.max_age)))
    elif args.command == "doctor":
        raise SystemExit(asyncio.run(run_doctor_cli(settings, as_json=args.as_json)))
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
