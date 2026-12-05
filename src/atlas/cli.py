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
    "tool_call": "Appel d'outil",
    "json": "JSON strict",
    "embedding": "Embeddings",
    "dimension": "Dimension et modèle épinglés",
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
        print(f"Mot de passe de {username!r} mis à jour ; sessions révoquées.")
    except Exception as exc:
        print(f"Impossible de modifier le mot de passe : {exc}", file=sys.stderr)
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
    print("Diagnostic des modèles ATLAS")
    print("============================")
    for check in run["checks"]:
        label = DOCTOR_CHECK_LABELS.get(check["key"], check["key"])
        status = "RÉUSSI" if check["status"] == "pass" else "ÉCHEC"
        print(f"[{status}] {label} ({check['model']}) — {check['latency_ms']} ms")
        print(f"         {check['message']}")

    pinned = result.get("pinned")
    if pinned is None:
        print("Aucune configuration épinglée : le diagnostic a échoué.")
    else:
        print(f"Dimension épinglée : {pinned['embedding_dimension']}")
        print(f"Modèles épinglés : {pinned['chat_model']} / {pinned['embedding_model']}")
    print(f"Résultat : {'réussi' if run['status'] == 'passed' else 'échec'}")


def _prompt_password() -> str:
    password = getpass.getpass("Mot de passe : ")
    confirm = getpass.getpass("Confirmer le mot de passe : ")
    if password != confirm:
        raise SystemExit("Les mots de passe ne correspondent pas.")
    if len(password) < 12:
        raise SystemExit("Le mot de passe doit contenir au moins 12 caractères.")
    return password


if __name__ == "__main__":
    main()
