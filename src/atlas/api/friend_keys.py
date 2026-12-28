"""Owner-only friend API key management endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.api.deps import (
    get_db,
    get_owner_session,
    require_owner_session_csrf,
)
from atlas.friend_keys import (
    create_friend_key,
    friend_key_dict,
    get_friend_key,
    list_friend_keys,
    revoke_friend_key,
    update_friend_key,
)
from atlas.models import AuthSession
from atlas.oauth import list_connections, revoke_connection

router = APIRouter(prefix="/api/friend-keys", tags=["friend-keys"])

Db = Annotated[AsyncSession, Depends(get_db)]


class FriendKeyCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = None
    course_scopes: list[str] | None = None
    expires_at: datetime | None = None
    note: str | None = None


class FriendKeyUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = None
    course_scopes: list[str] | None = None
    expires_at: datetime | None = None
    note: str | None = None


@router.get("")
async def list_keys(
    db: Db,
    session: Annotated[AuthSession, Depends(get_owner_session)],
) -> dict[str, Any]:
    rows = await list_friend_keys(db)
    items = []
    for row in rows:
        connections = await list_connections(db, row.id)
        active = sum(connection["status"] == "active" for connection in connections)
        items.append({**friend_key_dict(row), "active_connections": active})
    return {"items": items}


@router.post("", status_code=201)
async def create_key(
    payload: FriendKeyCreateRequest,
    db: Db,
    session: Annotated[AuthSession, Depends(require_owner_session_csrf)],
) -> dict[str, Any]:
    row, secret = await create_friend_key(
        db,
        label=payload.label,
        course_scopes=payload.course_scopes,
        expires_at=payload.expires_at,
        note=payload.note,
        actor=session.user.username,
        source="web",
    )
    return {**friend_key_dict(row), "secret": secret}


@router.get("/{key_id}")
async def show_key(
    key_id: str,
    db: Db,
    session: Annotated[AuthSession, Depends(get_owner_session)],
) -> dict[str, Any]:
    row = await get_friend_key(db, key_id)
    return friend_key_dict(row)


@router.patch("/{key_id}")
async def edit_key(
    key_id: str,
    payload: FriendKeyUpdateRequest,
    db: Db,
    session: Annotated[AuthSession, Depends(require_owner_session_csrf)],
) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    fields = payload.model_fields_set
    if "label" in fields:
        updates["label"] = payload.label
    if "course_scopes" in fields:
        updates["course_scopes"] = payload.course_scopes
    if "expires_at" in fields:
        updates["expires_at"] = payload.expires_at
    if "note" in fields:
        updates["note"] = payload.note
    row = await update_friend_key(
        db,
        key_id,
        actor=session.user.username,
        source="web",
        **updates,
    )
    return friend_key_dict(row)


@router.post("/{key_id}/revoke")
async def revoke_key(
    key_id: str,
    db: Db,
    session: Annotated[AuthSession, Depends(require_owner_session_csrf)],
) -> dict[str, Any]:
    row = await revoke_friend_key(
        db,
        key_id,
        actor=session.user.username,
        source="web",
    )
    return friend_key_dict(row)


@router.get("/{key_id}/connections")
async def list_key_connections(
    key_id: str,
    db: Db,
    session: Annotated[AuthSession, Depends(get_owner_session)],
) -> dict[str, Any]:
    return {"items": await list_connections(db, key_id)}


@router.post("/{key_id}/connections/{connection_id}/revoke")
async def revoke_key_connection(
    key_id: str,
    connection_id: str,
    db: Db,
    session: Annotated[AuthSession, Depends(require_owner_session_csrf)],
) -> dict[str, Any]:
    return await revoke_connection(
        db, key_id, connection_id, actor=session.user.username, source="web"
    )
