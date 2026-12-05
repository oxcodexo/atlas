"""Operator CLI: local user management and container health probes."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import sys
from datetime import UTC, datetime

from sqlalchemy import desc, select

from atlas.auth_service import create_user, ensure_admin_user, set_user_password
from atlas.config import Settings, get_settings
from atlas.db import Database
from atlas.models import WorkerHeartbeat
from atlas.security import Security


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="atlas", description="ATLAS operator commands")
    parser.add_argument("--version", action="version", version="ATLAS 0.1.0")
    subparsers = parser.add_subparsers(dest="command", required=True)

    create = subparsers.add_parser("user-create", help="create the local account")
    create.add_argument("--username")
    create.add_argument("--password")

    reset = subparsers.add_parser("user-set-password", help="change the local password")
    reset.add_argument("--username")
    reset.add_argument("--password")

    subparsers.add_parser("bootstrap", help="create the account from configured secrets")

    health = subparsers.add_parser("worker-health", help="probe the worker heartbeat")
    health.add_argument("--max-age", type=float)

    subparsers.add_parser("version", help="print the version")

    args = parser.parse_args(argv)
    settings = get_settings()

    if args.command == "user-create":
        asyncio.run(_create_user(settings, args.username, args.password))
    elif args.command == "user-set-password":
        asyncio.run(_reset_password(settings, args.username, args.password))
    elif args.command == "bootstrap":
        asyncio.run(_bootstrap(settings))
    elif args.command == "worker-health":
        raise SystemExit(asyncio.run(_worker_health(settings, args.max_age)))
    elif args.command == "version":
        print(settings.version)


async def _create_user(settings: Settings, username: str | None, password: str | None) -> None:
    username = username or settings.admin_username
    password = password or _prompt_password()
    db = Database(settings.database_dsn)
    try:
        async with db.session() as session:
            await create_user(session, Security(settings), username, password)
        print(f"Utilisateur {username!r} créé.")
    except Exception as exc:
        print(f"Impossible de créer l'utilisateur : {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    finally:
        await db.dispose()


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


async def _bootstrap(settings: Settings) -> None:
    if settings.admin_password is None:
        print(
            "ATLAS_ADMIN_PASSWORD ou ATLAS_ADMIN_PASSWORD_FILE est requis.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    db = Database(settings.database_dsn)
    try:
        async with db.session() as session:
            user = await ensure_admin_user(session, Security(settings), settings)
        print(f"Compte local prêt : {user.username if user else settings.admin_username}")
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
