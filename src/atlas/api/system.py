"""System health endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request

from atlas.api.deps import get_current_session
from atlas.health import HealthChecker
from atlas.models import AuthSession

router = APIRouter(prefix="/api/system", tags=["system"])


@router.get("/health")
async def system_health(
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
) -> dict[str, Any]:
    checker: HealthChecker = request.app.state.health_checker
    return await checker.snapshot()
