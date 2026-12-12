"""Mastery overview, concept detail, and attempt history endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.api.deps import get_current_session, get_db
from atlas.models import AuthSession
from atlas.progress import ProgressService
from atlas.scopes import Course

router = APIRouter(prefix="/api/progress", tags=["progress"])


@router.get("")
async def progress_overview(
    session: Annotated[AuthSession, Depends(get_current_session)],
    db: Annotated[AsyncSession, Depends(get_db)],
    course: Course | None = None,
    recent: Annotated[int, Query(ge=1, le=50)] = 10,
) -> dict[str, Any]:
    return await ProgressService().overview(
        db,
        user_id=session.user_id,
        course=course,
        recent_limit=recent,
    )


@router.get("/attempts")
async def progress_attempts(
    session: Annotated[AuthSession, Depends(get_current_session)],
    db: Annotated[AsyncSession, Depends(get_db)],
    course: Course | None = None,
    concept_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict[str, Any]:
    items = await ProgressService().attempts(
        db,
        user_id=session.user_id,
        course=course,
        concept_id=concept_id,
        limit=limit,
    )
    return {"items": items}


@router.get("/concepts/{concept_id}")
async def progress_concept(
    concept_id: str,
    session: Annotated[AuthSession, Depends(get_current_session)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    concept = await ProgressService().concept_detail(
        db,
        user_id=session.user_id,
        concept_id=concept_id,
    )
    return {"concept": concept}
