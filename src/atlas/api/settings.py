"""Allowlisted runtime settings endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.api.deps import (
    get_current_session,
    get_db,
    get_settings,
    require_session_csrf,
)
from atlas.config import Settings
from atlas.errors import ApiError
from atlas.models import AuthSession
from atlas.runtime_settings import (
    IngestionSettingsValidationError,
    reset_ingestion_settings,
    resolve_ingestion_settings,
    save_ingestion_settings,
    validate_ingestion_update,
)

router = APIRouter(prefix="/api/settings", tags=["settings"])

Db = Annotated[AsyncSession, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


@router.get("")
async def read_settings(
    db: Db,
    settings: SettingsDep,
    session: Annotated[AuthSession, Depends(get_current_session)],
) -> dict[str, Any]:
    resolved = await resolve_ingestion_settings(db, settings)
    return resolved.as_dict()


@router.put("/ingestion")
async def update_ingestion_settings(
    db: Db,
    settings: SettingsDep,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    payload: Annotated[Any, Body()] = None,
) -> dict[str, Any]:
    try:
        values = validate_ingestion_update(payload)
    except IngestionSettingsValidationError as exc:
        raise ApiError(
            "settings.invalid",
            "The ingestion settings are invalid.",
            status_code=422,
            details={"fields": exc.fields},
        ) from exc
    await save_ingestion_settings(db, values)
    resolved = await resolve_ingestion_settings(db, settings)
    return resolved.as_dict()


@router.delete("/ingestion")
async def reset_ingestion_settings_endpoint(
    db: Db,
    settings: SettingsDep,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
) -> dict[str, Any]:
    await reset_ingestion_settings(db)
    resolved = await resolve_ingestion_settings(db, settings)
    return resolved.as_dict()
