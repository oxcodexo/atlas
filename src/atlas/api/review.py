"""Review queue endpoints for wiki pages, quiz items, and exam simulations."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.api.common import actor_name, refresh_embedding
from atlas.api.deps import get_current_session, get_db, require_session_csrf
from atlas.models import AuthSession
from atlas.review import ReviewError, ReviewService
from atlas.scopes import Course
from atlas.wiki import WikiService

ReviewKind = Literal["wiki_page", "quiz_item", "short_answer_grade", "exam_simulation"]
ReviewTier = Literal["normal", "exam-critical"]
ReviewStatus = Literal["pending", "approved", "rejected", "changes_requested", "withdrawn"]
ReviewDecision = Literal["approved", "rejected", "changes_requested"]

router = APIRouter(prefix="/api/review", tags=["review"])


class ReviewSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ReviewKind
    target_id: str = Field(min_length=1, max_length=200)
    tier: ReviewTier = "normal"
    title: str | None = Field(default=None, min_length=1, max_length=300)
    course: Course | None = None
    assignee: str | None = Field(default=None, max_length=64)
    reason: str | None = None
    proposal: dict[str, Any] = Field(default_factory=dict)


class ReviewDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: ReviewDecision
    reason: str | None = None


class SeedReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course: Course = "ada"


def _review(request: Request) -> ReviewService:
    settings = request.app.state.settings
    wiki: WikiService = request.app.state.wiki
    return ReviewService(settings, wiki)


@router.get("/items")
async def list_review_items(
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
    db: Annotated[AsyncSession, Depends(get_db)],
    kind: ReviewKind | None = None,
    tier: ReviewTier | None = None,
    status: ReviewStatus | None = None,
    course: Course | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict[str, Any]:
    items = await _review(request).list_items(
        db,
        kind=kind,
        tier=tier,
        status=status,
        course=course,
        limit=limit,
    )
    return {"items": items}


@router.get("/pending-count")
async def pending_review_count(
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, int]:
    return {"pending_count": await _review(request).count_pending(db)}


@router.get("/items/{item_id}")
async def get_review_item(
    item_id: str,
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return {"item": await _review(request).get_item(db, _item_id(item_id))}


@router.post("/items", status_code=201)
async def submit_review_item(
    payload: ReviewSubmit,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    actor = await actor_name(db, session)
    item = await _review(request).submit(
        db,
        actor=actor,
        kind=payload.kind,
        target_id=payload.target_id,
        tier=payload.tier,
        title=payload.title,
        course=payload.course,
        assignee=payload.assignee,
        reason=payload.reason,
        proposal=payload.proposal,
    )
    return {"item": item}


@router.post("/items/{item_id}/decide")
async def decide_review_item(
    item_id: str,
    payload: ReviewDecisionRequest,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    actor = await actor_name(db, session)
    item = await _review(request).decide(
        db,
        actor=actor,
        item_id=_item_id(item_id),
        decision=payload.decision,
        reason=payload.reason,
    )
    if payload.decision == "approved" and item["kind"] == "wiki_page":
        await refresh_embedding(request, db, item["target_id"])
    return {"item": item}


@router.post("/seed", status_code=201)
async def seed_review_item(
    payload: SeedReviewRequest,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    actor = await actor_name(db, session)
    item = await _review(request).seed_demo(
        db,
        actor=actor,
        course=payload.course,
    )
    return {"item": item}


def _item_id(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise ReviewError(
            "review.item_not_found",
            "The review item was not found.",
            status_code=404,
            details={"review_item_id": value},
        ) from exc
