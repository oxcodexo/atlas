"""Issue and rotate the per-scope MCP bearer tokens.

Only SHA-256 hashes are stored. A rotation writes the new hash immediately, so
the study service picks it up on the next request without a restart.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.models import McpToken, utcnow
from atlas.scopes import MCP_SCOPES
from atlas.security import Security

MIN_TOKEN_LENGTH = 16


class McpTokenError(Exception):
    """A token cannot be issued for the requested scope."""


def validate_token(token: str) -> str:
    value = token.strip()
    if len(value) < MIN_TOKEN_LENGTH:
        raise McpTokenError(f"MCP tokens must contain at least {MIN_TOKEN_LENGTH} characters.")
    return value


async def rotate_mcp_token(
    session: AsyncSession,
    scope: str,
    *,
    token: str | None = None,
) -> str:
    """Replace one scope's token and return the new plaintext value once.

    The new hash is committed immediately so other processes see the rotation on
    their next request. The plaintext is never stored.
    """

    if scope not in MCP_SCOPES:
        raise McpTokenError(f"Unknown MCP scope: {scope}")
    value = validate_token(token) if token is not None else Security.new_token()
    row = await session.get(McpToken, scope)
    if row is None:
        row = McpToken(scope=scope, token_hash=Security.token_hash(value))
        session.add(row)
    else:
        row.token_hash = Security.token_hash(value)
        row.rotated_at = utcnow()
    await session.commit()
    return value


async def resolve_token_scope(session: AsyncSession, token: str) -> str | None:
    """Return the scope that owns an active token, or ``None``."""

    if not token:
        return None
    return await session.scalar(
        select(McpToken.scope).where(McpToken.token_hash == Security.token_hash(token))
    )


async def token_status(session: AsyncSession) -> list[dict[str, object]]:
    """Return non-secret token metadata for operator checks."""

    rows = {row.scope: row for row in await session.scalars(select(McpToken))}
    return [
        {
            "scope": scope,
            "configured": scope in rows,
            "created_at": rows[scope].created_at if scope in rows else None,
            "rotated_at": rows[scope].rotated_at if scope in rows else None,
        }
        for scope in MCP_SCOPES
    ]
