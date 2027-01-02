"""Owner-only management for the single internal MCP token."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.api.deps import (
    get_db,
    get_owner_session,
    require_owner_session_csrf,
)
from atlas.mcp_tokens import (
    get_internal_token,
    internal_token_dict,
    revoke_mcp_token,
    rotate_mcp_token,
)
from atlas.models import AuthSession
from atlas.scopes import MCP_OWNER_SCOPE

router = APIRouter(prefix="/api/internal-mcp-token", tags=["internal-mcp-token"])

Db = Annotated[AsyncSession, Depends(get_db)]


@router.get("")
async def read_internal_token(
    db: Db,
    session: Annotated[AuthSession, Depends(get_owner_session)],
) -> dict[str, Any]:
    return internal_token_dict(await get_internal_token(db))


@router.post("/rotate")
async def rotate_internal_token(
    db: Db,
    session: Annotated[AuthSession, Depends(require_owner_session_csrf)],
) -> dict[str, Any]:
    secret = await rotate_mcp_token(
        db,
        MCP_OWNER_SCOPE,
        actor=session.user.username,
        source="web",
    )
    row = await get_internal_token(db)
    return {**internal_token_dict(row), "secret": secret}


@router.post("/revoke")
async def revoke_internal_token(
    db: Db,
    session: Annotated[AuthSession, Depends(require_owner_session_csrf)],
) -> dict[str, Any]:
    row = await revoke_mcp_token(
        db,
        MCP_OWNER_SCOPE,
        actor=session.user.username,
        source="web",
    )
    return internal_token_dict(row)
