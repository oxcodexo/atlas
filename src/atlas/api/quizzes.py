"""Quiz generation, listing, and detail endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.api.common import actor_name
from atlas.api.deps import get_current_session, get_db, require_session_csrf
from atlas.language import UserLanguage, ui_language_or_default
from atlas.models import AuthSession, User
from atlas.quizzes import QuizError, QuizService, SubmittedAnswer
from atlas.review import ReviewService
from atlas.scopes import Course
from atlas.wiki import WikiService

QuizMode = Literal["multiple_choice", "numeric"]
QuizDifficulty = Literal["easy", "medium", "hard"]
QuizStatus = Literal["generating", "approved", "pending_review", "failed"]

router = APIRouter(prefix="/api/quizzes", tags=["quizzes"])


class QuizGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course: Course
    concept_ids: list[str] = Field(min_length=1, max_length=10)
    mode: QuizMode = "multiple_choice"
    count: int = Field(default=5, ge=1, le=20)
    difficulty: QuizDifficulty | None = None
    language: UserLanguage | None = None
    exam_critical: bool = False


class QuizAttemptAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: str = Field(min_length=1, max_length=100)
    choice_id: str | None = Field(default=None, max_length=100)
    value: str | None = Field(default=None, max_length=100)


class QuizAttemptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: list[QuizAttemptAnswerRequest] = Field(max_length=100)
    duration_seconds: int = 0


def _service(request: Request) -> QuizService:
    settings = request.app.state.settings
    wiki: WikiService = request.app.state.wiki
    return QuizService(
        settings,
        ReviewService(settings, wiki),
        http_transport=request.app.state.router_transport,
    )


@router.post("/generate", status_code=201)
async def generate_quiz(
    payload: QuizGenerateRequest,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    actor = await actor_name(db, session)
    user = await db.get(User, session.user_id)
    result = await _service(request).generate(
        db,
        actor=actor,
        course=payload.course,
        concept_ids=payload.concept_ids,
        mode=payload.mode,
        count=payload.count,
        difficulty=payload.difficulty,
        requested_language=payload.language,
        ui_language=ui_language_or_default(user.language if user is not None else None),
        exam_critical=payload.exam_critical,
    )
    return {
        "quiz": result.quiz,
        "review_items": result.review_items,
        "language": result.language,
        "language_source": result.language_source,
    }


@router.get("")
async def list_quizzes(
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
    db: Annotated[AsyncSession, Depends(get_db)],
    course: Course | None = None,
    status: QuizStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict[str, Any]:
    items = await _service(request).list_quizzes(
        db,
        course=course,
        status=status,
        limit=limit,
    )
    return {"items": items}


@router.get("/{quiz_id}")
async def get_quiz(
    quiz_id: str,
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return {"quiz": await _service(request).get_quiz(db, _quiz_id(quiz_id))}


@router.post("/{quiz_id}/attempts", status_code=201)
async def submit_quiz_attempt(
    quiz_id: str,
    payload: QuizAttemptRequest,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    attempt = await _service(request).submit_attempt(
        db,
        quiz_id=_quiz_id(quiz_id),
        user_id=session.user_id,
        actor=await actor_name(db, session),
        answers=[
            SubmittedAnswer(
                item_id=answer.item_id,
                choice_id=answer.choice_id,
                value=answer.value,
            )
            for answer in payload.answers
        ],
        duration_seconds=payload.duration_seconds,
    )
    return {"attempt": attempt}


@router.get("/{quiz_id}/attempts")
async def list_quiz_attempts(
    quiz_id: str,
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict[str, Any]:
    items = await _service(request).list_attempts(
        db,
        quiz_id=_quiz_id(quiz_id),
        user_id=session.user_id,
        limit=limit,
    )
    return {"items": items}


def _quiz_id(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise QuizError(
            "quiz.not_found",
            "The quiz was not found.",
            status_code=404,
            details={"quiz_id": value},
        ) from exc
