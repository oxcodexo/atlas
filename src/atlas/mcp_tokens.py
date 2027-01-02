"""Issue, rotate, and revoke internal MCP bearer tokens.

The primary credential is the single owner/internal token stored under the
reserved ``owner`` scope. It is accepted on every ``/mcp/{scope}`` path, where
the path scope remains the effective tool scope. Legacy per-scope rows remain
supported for backward compatibility.

Only SHA-256 hashes are stored. A rotation or revocation is committed
immediately, so the study service picks it up on the next request without a
restart.
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.models import AuditLog, McpToken, utcnow
from atlas.scopes import MCP_OWNER_SCOPE, MCP_SCOPES, MCP_TOKEN_SCOPES
from atlas.security import Security

MIN_TOKEN_LENGTH = 16
INTERNAL_TOKEN_PREFIX = "atlas_mcp_"
INTERNAL_TOKEN_MASKED = f"{INTERNAL_TOKEN_PREFIX}••••••••"
INTERNAL_TOKEN_ENV = "ATLAS_MCP_TOKEN"


class McpTokenError(Exception):
    """A token cannot be issued for the requested scope."""


def validate_token(token: str) -> str:
    value = token.strip()
    if len(value) < MIN_TOKEN_LENGTH:
        raise McpTokenError(f"MCP tokens must contain at least {MIN_TOKEN_LENGTH} characters.")
    return value


def generate_internal_token() -> str:
    """Return a fresh opaque internal MCP token with 256 bits of entropy."""

    return f"{INTERNAL_TOKEN_PREFIX}{secrets.token_urlsafe(32)}"


def _iso(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _normalize_scope(scope: str) -> str:
    if scope == "all":
        return MCP_OWNER_SCOPE
    if scope not in MCP_TOKEN_SCOPES:
        raise McpTokenError(f"Unknown MCP scope: {scope}")
    return scope


def _audit(
    session: AsyncSession,
    *,
    actor: str,
    action: str,
    scope: str,
    details: dict[str, Any],
    source: str | None = None,
) -> None:
    payload = dict(details)
    if source:
        payload["source"] = source
    session.add(
        AuditLog(
            actor=actor[:64],
            action=action,
            target_type="mcp_token",
            target_id=scope,
            details=payload,
        )
    )


async def rotate_mcp_token(
    session: AsyncSession,
    scope: str,
    *,
    token: str | None = None,
    actor: str | None = None,
    source: str | None = None,
) -> str:
    """Replace one token and return the new plaintext value once.

    ``scope="all"`` (or ``"owner"``) rotates the single internal token that
    covers every path scope. The new hash is committed immediately so other
    processes see the rotation on their next request. The plaintext is never
    stored.
    """

    stored_scope = _normalize_scope(scope)
    value = (
        validate_token(token)
        if token is not None
        else (
            generate_internal_token() if stored_scope == MCP_OWNER_SCOPE else Security.new_token()
        )
    )
    now = utcnow()
    row = await session.get(McpToken, stored_scope)
    if row is None:
        row = McpToken(
            scope=stored_scope,
            token_hash=Security.token_hash(value),
            created_at=now,
            revoked_at=None,
        )
        session.add(row)
    else:
        row.token_hash = Security.token_hash(value)
        row.rotated_at = now
        row.revoked_at = None
    if actor is not None:
        _audit(
            session,
            actor=actor,
            action="mcp_token.rotate",
            scope=stored_scope,
            details={
                "scope": stored_scope,
                "all_scopes": stored_scope == MCP_OWNER_SCOPE,
                "rotated_at": _iso(now),
            },
            source=source,
        )
    await session.commit()
    return value


async def revoke_mcp_token(
    session: AsyncSession,
    scope: str,
    *,
    actor: str,
    source: str | None = None,
) -> McpToken | None:
    """Revoke a stored token immediately. Idempotent for an unknown row."""

    stored_scope = _normalize_scope(scope)
    row = await session.get(McpToken, stored_scope)
    if row is None or row.revoked_at is not None:
        return row
    now = utcnow()
    row.revoked_at = now
    _audit(
        session,
        actor=actor,
        action="mcp_token.revoke",
        scope=stored_scope,
        details={
            "scope": stored_scope,
            "all_scopes": stored_scope == MCP_OWNER_SCOPE,
            "revoked_at": _iso(now),
        },
        source=source,
    )
    await session.commit()
    return row


async def resolve_token_scope(session: AsyncSession, token: str) -> str | None:
    """Return the stored scope that owns an active token, or ``None``."""

    if not token:
        return None
    digest = Security.token_hash(token)
    row = await session.scalar(select(McpToken).where(McpToken.token_hash == digest))
    if row is None or row.revoked_at is not None:
        return None
    if not Security.tokens_equal(row.token_hash, digest):
        return None
    return row.scope


async def get_internal_token(session: AsyncSession) -> McpToken | None:
    return await session.get(McpToken, MCP_OWNER_SCOPE)


def mcp_token_status(row: McpToken | None) -> str:
    if row is None:
        return "unconfigured"
    if row.revoked_at is not None:
        return "revoked"
    return "active"


def internal_token_dict(row: McpToken | None) -> dict[str, Any]:
    """Return non-secret metadata for the single internal MCP token."""

    return {
        "scope": "all",
        "configured": row is not None,
        "status": mcp_token_status(row),
        "scopes": list(MCP_SCOPES),
        "env_var": INTERNAL_TOKEN_ENV,
        "secret_masked": INTERNAL_TOKEN_MASKED if row is not None else None,
        "created_at": _iso(row.created_at) if row is not None else None,
        "rotated_at": _iso(row.rotated_at) if row is not None else None,
        "revoked_at": _iso(row.revoked_at) if row is not None else None,
    }


async def internal_token_status(session: AsyncSession) -> dict[str, Any]:
    return internal_token_dict(await get_internal_token(session))


async def token_status(session: AsyncSession) -> list[dict[str, object]]:
    """Return non-secret legacy per-scope token metadata for operator checks."""

    rows = {row.scope: row for row in await session.scalars(select(McpToken))}
    return [
        {
            "scope": scope,
            "configured": scope in rows,
            "created_at": rows[scope].created_at if scope in rows else None,
            "rotated_at": rows[scope].rotated_at if scope in rows else None,
            "revoked_at": rows[scope].revoked_at if scope in rows else None,
        }
        for scope in MCP_SCOPES
    ]
