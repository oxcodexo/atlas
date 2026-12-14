"""System health, model doctor, backup, audit, and usage endpoints."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.api.deps import get_current_session, get_db, require_session_csrf
from atlas.doctor import DoctorRunner
from atlas.health import HealthChecker
from atlas.models import (
    AuditLog,
    AuthSession,
    BackupRun,
    Job,
    RestoreTest,
    UsageEvent,
    utcnow,
)
from atlas.serialization import isoformat, job_dict
from atlas.wiki import json_safe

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
        http_transport=request.app.state.router_transport,
    )
    return await runner.latest()


@router.get("/jobs")
async def list_jobs(
    db: Annotated[AsyncSession, Depends(get_db)],
    session: Annotated[AuthSession, Depends(get_current_session)],
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    jobs = list(await db.scalars(select(Job).order_by(Job.created_at.desc()).limit(limit)))
    return {"items": [job_dict(job) for job in jobs]}


@router.get("/backups")
async def list_backups(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    session: Annotated[AuthSession, Depends(get_current_session)],
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    settings = request.app.state.settings
    runs = list(
        await db.scalars(select(BackupRun).order_by(BackupRun.created_at.desc()).limit(limit))
    )
    latest = runs[0] if runs else None
    last_restore = await db.scalar(
        select(RestoreTest)
        .where(RestoreTest.status == "succeeded")
        .order_by(RestoreTest.created_at.desc())
        .limit(1)
    )
    restore_tests = list(
        await db.scalars(select(RestoreTest).order_by(RestoreTest.created_at.desc()).limit(10))
    )
    return {
        "configured": settings.backup_configured,
        "latest": backup_dict(latest),
        "items": [backup_dict(run) for run in runs],
        "last_restore_test": restore_test_dict(last_restore),
        "restore_tests": [restore_test_dict(test) for test in restore_tests],
        "retention": {
            "daily": settings.backup_keep_daily,
            "weekly": settings.backup_keep_weekly,
            "monthly": settings.backup_keep_monthly,
        },
    }


@router.get("/audit")
async def list_audit(
    db: Annotated[AsyncSession, Depends(get_db)],
    session: Annotated[AuthSession, Depends(get_current_session)],
    limit: int = Query(default=50, ge=1, le=200),
    actor: str | None = Query(default=None, max_length=64),
    action: str | None = Query(default=None, max_length=64),
) -> dict[str, Any]:
    query = select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    if actor:
        query = query.where(AuditLog.actor == actor)
    if action:
        query = query.where(AuditLog.action == action)
    rows = list(await db.scalars(query.limit(limit)))
    return {"items": [audit_dict(row) for row in rows]}


@router.get("/usage")
async def usage_summary(
    db: Annotated[AsyncSession, Depends(get_db)],
    session: Annotated[AuthSession, Depends(get_current_session)],
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    cutoff = utcnow() - timedelta(days=days)
    totals = (
        await db.execute(
            select(
                func.count(UsageEvent.id),
                func.coalesce(func.sum(UsageEvent.prompt_tokens), 0),
                func.coalesce(func.sum(UsageEvent.completion_tokens), 0),
                func.coalesce(func.sum(UsageEvent.total_tokens), 0),
                func.coalesce(func.avg(UsageEvent.latency_ms), 0),
                func.sum(UsageEvent.estimated_cost_usd),
            ).where(UsageEvent.created_at >= cutoff)
        )
    ).one()
    rows = list(
        await db.scalars(
            select(UsageEvent)
            .where(UsageEvent.created_at >= cutoff)
            .order_by(UsageEvent.created_at.desc(), UsageEvent.id.desc())
            .limit(limit)
        )
    )
    calls, prompt_tokens, completion_tokens, total_tokens, avg_latency, cost = totals
    return {
        "days": days,
        "summary": {
            "calls": int(calls or 0),
            "prompt_tokens": int(prompt_tokens or 0),
            "completion_tokens": int(completion_tokens or 0),
            "total_tokens": int(total_tokens or 0),
            "average_latency_ms": round(float(avg_latency or 0), 1),
            "estimated_cost_usd": float(cost) if cost is not None else None,
        },
        "items": [usage_dict(row) for row in rows],
    }


@router.post("/doctor")
async def run_doctor(
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
) -> dict[str, Any]:
    runner = DoctorRunner(
        request.app.state.settings,
        request.app.state.db,
        http_transport=request.app.state.router_transport,
    )
    return await runner.run()


def backup_dict(run: BackupRun | None) -> dict[str, Any] | None:
    if run is None:
        return None
    return {
        "id": str(run.id),
        "trigger": run.trigger,
        "status": run.status,
        "snapshot_id": run.snapshot_id,
        "size_bytes": run.size_bytes,
        "database_bytes": run.database_bytes,
        "wiki_bytes": run.wiki_bytes,
        "sources_bytes": run.sources_bytes,
        "config_bytes": run.config_bytes,
        "error": run.error,
        "created_at": isoformat(run.created_at),
        "finished_at": isoformat(run.finished_at),
        "pruned_at": isoformat(run.pruned_at),
    }


def restore_test_dict(test: RestoreTest | None) -> dict[str, Any] | None:
    if test is None:
        return None
    return {
        "id": str(test.id),
        "backup_run_id": str(test.backup_run_id) if test.backup_run_id else None,
        "status": test.status,
        "details": json_safe(test.details or {}),
        "error": test.error,
        "duration_ms": test.duration_ms,
        "created_at": isoformat(test.created_at),
        "finished_at": isoformat(test.finished_at),
    }


def audit_dict(row: AuditLog) -> dict[str, Any]:
    return {
        "id": row.id,
        "actor": row.actor,
        "action": row.action,
        "target_type": row.target_type,
        "target_id": row.target_id,
        "details": json_safe(row.details or {}),
        "created_at": isoformat(row.created_at),
    }


def usage_dict(row: UsageEvent) -> dict[str, Any]:
    return {
        "id": row.id,
        "actor": row.actor,
        "task": row.task,
        "model": row.model,
        "prompt_tokens": row.prompt_tokens,
        "completion_tokens": row.completion_tokens,
        "total_tokens": row.total_tokens,
        "latency_ms": row.latency_ms,
        "estimated_cost_usd": (
            float(row.estimated_cost_usd) if row.estimated_cost_usd is not None else None
        ),
        "request_id": row.request_id,
        "details": json_safe(row.details or {}),
        "created_at": isoformat(row.created_at),
    }
