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
from atlas.errors import ApiError
from atlas.friend_keys import (
    create_friend_key,
    friend_key_dict,
    get_friend_key,
    list_friend_keys,
    parse_expiry_text,
    revoke_friend_key,
    update_friend_key,
)
from atlas.mcp_tokens import (
    INTERNAL_TOKEN_ENV,
    McpTokenError,
    get_internal_token,
    internal_token_dict,
    internal_token_status,
    revoke_mcp_token,
    rotate_mcp_token,
)
from atlas.models import BackupRun, McpToken, WorkerHeartbeat
from atlas.oauth import create_client, list_connections, revoke_connection
from atlas.oauth_clients import OAuthError
from atlas.scopes import COURSE_CODES, MCP_OWNER_SCOPE, MCP_SCOPES
from atlas.security import Security
from atlas.serialization import backup_dict, restore_test_dict

DOCTOR_CHECK_LABELS = {
    "chat": "Chat",
    "tool_call": "Tool call",
    "json": "Strict JSON",
    "embedding": "Embeddings",
    "dimension": "Pinned dimension and model",
}


async def _create_oauth_client(
    settings: Settings,
    *,
    name: str,
    redirect_uris: list[str],
    confidential: bool,
    as_json: bool,
) -> int:
    database = Database(settings.database_dsn)
    try:
        async with database.session() as session:
            row, secret = await create_client(
                session,
                name=name,
                redirect_uris=redirect_uris,
                confidential=confidential,
                actor="cli",
            )
    except OAuthError as exc:
        print(exc.description, file=sys.stderr)
        return 1
    finally:
        await database.dispose()
    body = {"client_id": row.client_id, "name": row.name, "redirect_uris": row.redirect_uris}
    if secret:
        body["client_secret"] = secret
    if as_json:
        print(json.dumps(body))
    else:
        for field, value in body.items():
            print(f"{field}: {value}")
    return 0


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
        help="issue the single all-scope internal MCP token (or a legacy scope token)",
    )
    rotate.add_argument(
        "--scope",
        choices=(*MCP_SCOPES, "all"),
        default="all",
        help=(
            "all (default) rotates the single token covering every scope; "
            "a named scope rotates a legacy per-scope token"
        ),
    )
    rotate.add_argument(
        "--token",
        help="use a supplied token instead of generating one",
    )
    rotate.add_argument("--json", action="store_true", dest="as_json")

    status = subparsers.add_parser(
        "mcp-token-status",
        help="show the internal MCP token status without revealing the secret",
    )
    status.add_argument("--json", action="store_true", dest="as_json")

    revoke = subparsers.add_parser(
        "mcp-token-revoke",
        help="revoke the internal MCP token (or a legacy scope token) immediately",
    )
    revoke.add_argument("--scope", choices=(*MCP_SCOPES, "all"), default="all")
    revoke.add_argument("--json", action="store_true", dest="as_json")

    friend_create = subparsers.add_parser(
        "friend-key-create",
        help="create a read-only friend API key and print its secret once",
    )
    friend_create.add_argument("--label", required=True)
    friend_create.add_argument(
        "--course",
        action="append",
        choices=(*COURSE_CODES, "all"),
        dest="courses",
        help="course scope to grant; repeat for multiple courses or use 'all'",
    )
    friend_create.add_argument(
        "--all-courses",
        action="store_true",
        help="grant all six current course codes explicitly",
    )
    friend_create.add_argument(
        "--expires-at",
        help="optional ISO 8601 expiry timestamp (for example 2026-12-31T23:00:00Z)",
    )
    friend_create.add_argument("--note")
    friend_create.add_argument("--json", action="store_true", dest="as_json")

    friend_list = subparsers.add_parser(
        "friend-key-list",
        help="list friend API keys without revealing secrets",
    )
    friend_list.add_argument("--json", action="store_true", dest="as_json")

    friend_show = subparsers.add_parser(
        "friend-key-show",
        help="show one friend API key's masked metadata",
    )
    friend_show.add_argument("key_id")
    friend_show.add_argument("--json", action="store_true", dest="as_json")

    friend_update = subparsers.add_parser(
        "friend-key-update",
        help="change a friend API key's label, courses, expiry, or note",
    )
    friend_update.add_argument("key_id")
    friend_update.add_argument("--label")
    friend_update.add_argument(
        "--course",
        action="append",
        choices=(*COURSE_CODES, "all"),
        dest="courses",
        help="replace the course scopes; repeat for multiple courses or use 'all'",
    )
    friend_update.add_argument(
        "--all-courses",
        action="store_true",
        help="replace the course scopes with all six current course codes",
    )
    friend_update.add_argument("--expires-at", help="new ISO 8601 expiry timestamp")
    friend_update.add_argument(
        "--clear-expiry",
        action="store_true",
        help="remove the expiry timestamp",
    )
    friend_update.add_argument("--note")
    friend_update.add_argument(
        "--clear-note",
        action="store_true",
        help="remove the note",
    )
    friend_update.add_argument("--json", action="store_true", dest="as_json")

    friend_revoke = subparsers.add_parser(
        "friend-key-revoke",
        help="revoke a friend API key immediately",
    )
    friend_revoke.add_argument("key_id")
    friend_revoke.add_argument("--json", action="store_true", dest="as_json")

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
        help="root directory for restored configuration (default: backup_dir/restored-config)",
    )
    backup_restore.add_argument("--skip-database", action="store_true")
    backup_restore.add_argument("--skip-files", action="store_true")

    restore_test = subparsers.add_parser(
        "backup-test-restore",
        help="rehearse a restore without touching the live database",
    )
    restore_test.add_argument("--backup-id")

    subparsers.add_parser("version", help="print the version")

    for command, description in (
        ("friend-key-connection-list", "list a friend API key's OAuth connections"),
        ("friend-key-connection-revoke", "revoke one OAuth connection of a friend API key"),
    ):
        connections = subparsers.add_parser(command, help=description)
        connections.add_argument("key_id")
        if command.endswith("revoke"):
            connections.add_argument("connection_id")
        connections.add_argument("--json", action="store_true", dest="as_json")

    oauth_create = subparsers.add_parser(
        "oauth-client-create",
        help="pre-register an OAuth client and print any client secret once",
    )
    oauth_create.add_argument("--name", required=True)
    oauth_create.add_argument(
        "--redirect-uri", action="append", required=True, dest="redirect_uris"
    )
    oauth_create.add_argument("--confidential", action="store_true")
    oauth_create.add_argument("--json", action="store_true", dest="as_json")

    args = parser.parse_args(argv)
    settings = get_settings()

    if args.command == "user-set-password":
        asyncio.run(_reset_password(settings, args.username, args.password))
    elif args.command == "worker-health":
        raise SystemExit(asyncio.run(_worker_health(settings, args.max_age)))
    elif args.command == "doctor":
        raise SystemExit(asyncio.run(run_doctor_cli(settings, as_json=args.as_json)))
    elif args.command == "mcp-token-rotate":
        raise SystemExit(
            asyncio.run(
                _rotate_tokens(
                    settings,
                    args.scope,
                    args.token,
                    as_json=args.as_json,
                )
            )
        )
    elif args.command == "mcp-token-status":
        raise SystemExit(asyncio.run(_print_token_status(settings, as_json=args.as_json)))
    elif args.command == "mcp-token-revoke":
        raise SystemExit(
            asyncio.run(
                _revoke_token(
                    settings,
                    args.scope,
                    as_json=args.as_json,
                )
            )
        )
    elif args.command == "friend-key-create":
        raise SystemExit(
            asyncio.run(
                create_friend_key_cli(
                    settings,
                    label=args.label,
                    courses=args.courses or [],
                    all_courses=args.all_courses,
                    expires_at=args.expires_at,
                    note=args.note,
                    as_json=args.as_json,
                )
            )
        )
    elif args.command == "friend-key-list":
        raise SystemExit(asyncio.run(list_friend_keys_cli(settings, as_json=args.as_json)))
    elif args.command == "friend-key-show":
        raise SystemExit(
            asyncio.run(show_friend_key_cli(settings, args.key_id, as_json=args.as_json))
        )
    elif args.command == "friend-key-update":
        raise SystemExit(
            asyncio.run(
                update_friend_key_cli(
                    settings,
                    args.key_id,
                    label=args.label,
                    courses=args.courses,
                    all_courses=args.all_courses,
                    expires_at=args.expires_at,
                    clear_expiry=args.clear_expiry,
                    note=args.note,
                    clear_note=args.clear_note,
                    as_json=args.as_json,
                )
            )
        )
    elif args.command == "friend-key-revoke":
        raise SystemExit(
            asyncio.run(revoke_friend_key_cli(settings, args.key_id, as_json=args.as_json))
        )
    elif args.command in ("friend-key-connection-list", "friend-key-connection-revoke"):
        raise SystemExit(
            asyncio.run(
                _friend_key_connections_cli(
                    settings,
                    args.key_id,
                    getattr(args, "connection_id", None),
                    as_json=args.as_json,
                )
            )
        )
    elif args.command == "oauth-client-create":
        raise SystemExit(
            asyncio.run(
                _create_oauth_client(
                    settings,
                    name=args.name,
                    redirect_uris=args.redirect_uris,
                    confidential=args.confidential,
                    as_json=args.as_json,
                )
            )
        )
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


async def _rotate_tokens(
    settings: Settings,
    scope: str,
    token: str | None,
    *,
    as_json: bool = False,
) -> int:
    stored_scope = MCP_OWNER_SCOPE if scope == "all" else scope
    db = Database(settings.database_dsn)
    try:
        async with db.session() as session:
            value = await rotate_mcp_token(
                session,
                stored_scope,
                token=token,
                actor=settings.admin_username,
                source="cli",
            )
            if stored_scope == MCP_OWNER_SCOPE:
                row = await get_internal_token(session)
                body = {**internal_token_dict(row), "secret": value}
                if as_json:
                    print(json.dumps(body, ensure_ascii=False, indent=2))
                else:
                    print(f"{INTERNAL_TOKEN_ENV}={value}")
            else:
                row = await session.get(McpToken, stored_scope)
                body = {
                    "scope": stored_scope,
                    "configured": row is not None,
                    "created_at": internal_token_dict(row)["created_at"],
                    "rotated_at": internal_token_dict(row)["rotated_at"],
                    "secret": value,
                }
                if as_json:
                    print(json.dumps(body, ensure_ascii=False, indent=2))
                else:
                    print(f"MCP token for {stored_scope!r}: {value}")
    except McpTokenError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Could not rotate the MCP token: {exc}", file=sys.stderr)
        return 1
    finally:
        await db.dispose()
    return 0


async def _revoke_token(settings: Settings, scope: str, *, as_json: bool) -> int:
    stored_scope = MCP_OWNER_SCOPE if scope == "all" else scope
    db = Database(settings.database_dsn)
    try:
        async with db.session() as session:
            row = await revoke_mcp_token(
                session,
                stored_scope,
                actor=settings.admin_username,
                source="cli",
            )
            if stored_scope == MCP_OWNER_SCOPE:
                body = internal_token_dict(row)
            else:
                body = {
                    "scope": stored_scope,
                    "configured": row is not None,
                    "status": "revoked" if row is not None else "unconfigured",
                    "revoked_at": internal_token_dict(row)["revoked_at"],
                }
    except McpTokenError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Could not revoke the MCP token: {exc}", file=sys.stderr)
        return 1
    finally:
        await db.dispose()
    if as_json:
        print(json.dumps(body, ensure_ascii=False, indent=2))
        return 0
    print(f"Scope: {body['scope']}")
    print(f"Status: {body['status']}")
    print(f"Revoked at: {body.get('revoked_at') or '-'}")
    return 0


async def _print_token_status(settings: Settings, *, as_json: bool) -> int:
    db = Database(settings.database_dsn)
    try:
        async with db.session() as session:
            body = await internal_token_status(session)
    finally:
        await db.dispose()
    if as_json:
        print(json.dumps(body, ensure_ascii=False, indent=2))
        return 0
    print(f"Scope: {body['scope']} ({', '.join(body['scopes'])})")
    print(f"Configured: {'yes' if body['configured'] else 'no'}")
    print(f"Status: {body['status']}")
    print(f"Secret mask: {body['secret_masked'] or '-'}")
    print(f"Created at: {body['created_at'] or '-'}")
    print(f"Rotated at: {body['rotated_at'] or '-'}")
    print(f"Revoked at: {body['revoked_at'] or '-'}")
    return 0


def _print_friend_key_metadata(body: dict[str, Any], *, include_masked: bool = True) -> None:
    print(f"ID: {body['id']}")
    print(f"Label: {body['label']}")
    print(f"Status: {body['status']}")
    print(f"Courses: {', '.join(body['course_scopes'])}")
    print(f"Expires at: {body['expires_at'] or '-'}")
    print(f"Note: {body['note'] or '-'}")
    print(f"Created at: {body['created_at']}")
    print(f"Updated at: {body['updated_at']}")
    print(f"Last used: {body['last_used_at'] or 'never'}")
    print(f"Revoked at: {body['revoked_at'] or '-'}")
    if include_masked:
        print(f"Secret mask: {body['secret_masked']}")


async def create_friend_key_cli(
    settings: Settings,
    *,
    label: str | None,
    courses: list[str] | None,
    all_courses: bool = False,
    expires_at: str | None = None,
    note: str | None = None,
    as_json: bool = False,
    db: Database | None = None,
) -> int:
    scopes = list(courses or [])
    if all_courses:
        scopes.append("all")
    owns_db = db is None
    database = db or Database(settings.database_dsn)
    try:
        expiry = parse_expiry_text(expires_at) if expires_at is not None else None
        async with database.session() as session:
            row, secret = await create_friend_key(
                session,
                label=label,
                course_scopes=scopes,
                expires_at=expiry,
                note=note,
                actor=settings.admin_username,
                source="cli",
            )
    except ApiError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    finally:
        if owns_db:
            await database.dispose()

    body = friend_key_dict(row)
    if as_json:
        print(json.dumps({**body, "secret": secret}, ensure_ascii=False, indent=2))
        return 0
    _print_friend_key_metadata(body, include_masked=False)
    print(f"Secret (shown once): {secret}")
    return 0


async def list_friend_keys_cli(
    settings: Settings,
    *,
    as_json: bool = False,
    db: Database | None = None,
) -> int:
    owns_db = db is None
    database = db or Database(settings.database_dsn)
    try:
        async with database.session() as session:
            rows = await list_friend_keys(session)
    except ApiError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    finally:
        if owns_db:
            await database.dispose()

    bodies = [friend_key_dict(row) for row in rows]
    if as_json:
        print(json.dumps(bodies, ensure_ascii=False, indent=2))
        return 0
    if not bodies:
        print("No friend API keys.")
        return 0
    for body in bodies:
        print(
            f"{body['id']}  {body['label']}  status={body['status']}  "
            f"courses={','.join(body['course_scopes'])}  "
            f"expires={body['expires_at'] or '-'}  "
            f"last_used={body['last_used_at'] or 'never'}  "
            f"created={body['created_at']}  secret={body['secret_masked']}"
        )
    return 0


async def show_friend_key_cli(
    settings: Settings,
    key_id: str,
    *,
    as_json: bool = False,
    db: Database | None = None,
) -> int:
    owns_db = db is None
    database = db or Database(settings.database_dsn)
    try:
        async with database.session() as session:
            row = await get_friend_key(session, key_id)
    except ApiError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    finally:
        if owns_db:
            await database.dispose()

    body = friend_key_dict(row)
    if as_json:
        print(json.dumps(body, ensure_ascii=False, indent=2))
        return 0
    _print_friend_key_metadata(body)
    return 0


async def update_friend_key_cli(
    settings: Settings,
    key_id: str,
    *,
    label: str | None = None,
    courses: list[str] | None = None,
    all_courses: bool = False,
    expires_at: str | None = None,
    clear_expiry: bool = False,
    note: str | None = None,
    clear_note: bool = False,
    as_json: bool = False,
    db: Database | None = None,
) -> int:
    if expires_at is not None and clear_expiry:
        print("Use either --expires-at or --clear-expiry, not both.", file=sys.stderr)
        return 1
    if note is not None and clear_note:
        print("Use either --note or --clear-note, not both.", file=sys.stderr)
        return 1

    updates: dict[str, object] = {}
    if label is not None:
        updates["label"] = label
    if courses is not None or all_courses:
        scopes = list(courses or [])
        if all_courses:
            scopes.append("all")
        updates["course_scopes"] = scopes
    if clear_expiry:
        updates["expires_at"] = None
    elif expires_at is not None:
        try:
            updates["expires_at"] = parse_expiry_text(expires_at)
        except ApiError as exc:
            print(f"{exc.code}: {exc.message}", file=sys.stderr)
            return 1
    if clear_note:
        updates["note"] = None
    elif note is not None:
        updates["note"] = note
    if not updates:
        print("No friend key changes were specified.", file=sys.stderr)
        return 1

    owns_db = db is None
    database = db or Database(settings.database_dsn)
    try:
        async with database.session() as session:
            row = await update_friend_key(
                session,
                key_id,
                actor=settings.admin_username,
                source="cli",
                **updates,
            )
    except ApiError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    finally:
        if owns_db:
            await database.dispose()

    body = friend_key_dict(row)
    if as_json:
        print(json.dumps(body, ensure_ascii=False, indent=2))
        return 0
    _print_friend_key_metadata(body)
    return 0


async def revoke_friend_key_cli(
    settings: Settings,
    key_id: str,
    *,
    as_json: bool = False,
    db: Database | None = None,
) -> int:
    owns_db = db is None
    database = db or Database(settings.database_dsn)
    try:
        async with database.session() as session:
            row = await revoke_friend_key(
                session,
                key_id,
                actor=settings.admin_username,
                source="cli",
            )
    except ApiError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    finally:
        if owns_db:
            await database.dispose()

    body = friend_key_dict(row)
    if as_json:
        print(json.dumps(body, ensure_ascii=False, indent=2))
        return 0
    _print_friend_key_metadata(body)
    return 0


async def _friend_key_connections_cli(
    settings: Settings, key_id: str, connection_id: str | None, *, as_json: bool
) -> int:
    """List a key's OAuth connections, or revoke the one named."""
    database = Database(settings.database_dsn)
    try:
        async with database.session() as session:
            if connection_id is None:
                items = await list_connections(session, key_id)
            else:
                items = [
                    await revoke_connection(
                        session,
                        key_id,
                        connection_id,
                        actor=settings.admin_username,
                        source="cli",
                    )
                ]
    except ApiError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    finally:
        await database.dispose()

    if as_json:
        body = {"items": items} if connection_id is None else items[0]
        print(json.dumps(body, ensure_ascii=False, indent=2))
        return 0
    if not items:
        print("No OAuth connections.")
    for item in items:
        print(
            f"{item['id']}  {item['status']}  {item['client_name']} ({item['client_id']})  "
            f"courses: {','.join(item['course_scopes'])}  created: {item['created_at']}  "
            f"last used: {item['last_used_at'] or 'never'}"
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
        print(json.dumps(backup_dict(run), ensure_ascii=False, indent=2))
        if not test_restore:
            return 0
        test = await service.test_restore()
        print(json.dumps(restore_test_dict(test), ensure_ascii=False, indent=2))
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
    bodies = [backup_dict(row) for row in rows]
    if as_json:
        print(json.dumps(bodies, ensure_ascii=False, indent=2))
        return 0
    print("CREATED AT                  STATUS     SIZE       SNAPSHOT")
    for body in bodies:
        assert body is not None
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
        print(json.dumps(restore_test_dict(test), ensure_ascii=False, indent=2))
        return 0 if test.status == "succeeded" else 1
    except BackupError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    finally:
        await db.dispose()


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


def _format_bytes(value: int | None) -> str:
    if value is None:
        return "-"
    size = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} TiB"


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
