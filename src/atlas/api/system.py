"""System health and model doctor endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request

from atlas.api.deps import get_current_session, require_session_csrf
from atlas.doctor import DoctorRunner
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


@router.get("/doctor")
async def latest_doctor(
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
) -> dict[str, Any]:
    runner = DoctorRunner(
        request.app.state.settings,
        request.app.state.db,
        http_transport=request.app.state.doctor_transport,
    )
    return await runner.latest()


@router.post("/doctor")
async def run_doctor(
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
) -> dict[str, Any]:
    runner = DoctorRunner(
        request.app.state.settings,
        request.app.state.db,
        http_transport=request.app.state.doctor_transport,
    )
    return await runner.run()
