"""Wiki browse, search, read, note editing, review, and lint endpoints."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.api.deps import get_current_session, get_db, require_session_csrf
from atlas.api.sources import Course
from atlas.models import AuthSession, User
from atlas.wiki import WikiPageRecord, WikiService, page_dict

PageType = Literal["concept", "source", "synthesis", "report", "note"]
WikiStatus = Literal["draft", "approved", "deprecated"]

router = APIRouter(prefix="/api/wiki", tags=["wiki"])


class NoteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course: Course
    title: str = Field(min_length=1, max_length=300)
    body: str = ""
    tags: list[str] = Field(default_factory=list)
    concepts: list[str] = Field(default_factory=list)


class PageUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=300)
    body: str | None = None
    tags: list[str] | None = None
    concepts: list[str] | None = None


class RevertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    commit: str = Field(min_length=7, max_length=64)


def _wiki(request: Request) -> WikiService:
    service: WikiService = request.app.state.wiki
    return service


async def _actor(db: AsyncSession, session: AuthSession) -> str:
    user = await db.get(User, session.user_id)
    return user.username if user is not None else f"user-{session.user_id}"


def _write_response(
    page: WikiPageRecord,
    lint: dict[str, Any],
    commit: str | None,
) -> dict[str, Any]:
    return {"page": page_dict(page), "lint": lint, "commit": commit}


@router.post("/notes", status_code=201)
async def create_note(
    payload: NoteCreate,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    actor = await _actor(db, session)
    page, lint, commit = await _wiki(request).create_note(
        db,
        actor=actor,
        course=payload.course,
        title=payload.title,
        body=payload.body,
        tags=payload.tags,
        concepts=payload.concepts,
    )
    return _write_response(page, lint, commit)


@router.get("/pages")
async def list_pages(
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
    db: Annotated[AsyncSession, Depends(get_db)],
    q: Annotated[str, Query(max_length=200)] = "",
    course: Course | None = None,
    page_type: Annotated[PageType | None, Query(alias="type")] = None,
    status: WikiStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict[str, Any]:
    items = await _wiki(request).list_pages(
        db,
        q=q,
        course=course,
        page_type=page_type,
        status=status,
        limit=limit,
    )
    return {"query": q.strip(), "items": items}


@router.get("/pages/{page_id}")
async def get_page(
    page_id: str,
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
) -> dict[str, Any]:
    page = await _wiki(request).get_page(page_id)
    return {"page": page_dict(page)}


@router.put("/pages/{page_id}")
async def update_page(
    page_id: str,
    payload: PageUpdate,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    actor = await _actor(db, session)
    page, lint, commit = await _wiki(request).update_page(
        db,
        actor=actor,
        page_id=page_id,
        title=payload.title,
        body=payload.body,
        tags=payload.tags,
        concepts=payload.concepts,
    )
    return _write_response(page, lint, commit)


@router.post("/pages/{page_id}/approve")
async def approve_page(
    page_id: str,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    actor = await _actor(db, session)
    page, lint, commit = await _wiki(request).review_page(
        db,
        actor=actor,
        page_id=page_id,
        status="approved",
    )
    return _write_response(page, lint, commit)


@router.post("/pages/{page_id}/deprecate")
async def deprecate_page(
    page_id: str,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    actor = await _actor(db, session)
    page, lint, commit = await _wiki(request).review_page(
        db,
        actor=actor,
        page_id=page_id,
        status="deprecated",
    )
    return _write_response(page, lint, commit)


@router.get("/pages/{page_id}/history")
async def page_history(
    page_id: str,
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
) -> dict[str, Any]:
    items = await _wiki(request).history(page_id)
    return {"items": items}


@router.post("/pages/{page_id}/revert")
async def revert_page(
    page_id: str,
    payload: RevertRequest,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    actor = await _actor(db, session)
    page, lint, commit = await _wiki(request).revert_page(
        db,
        actor=actor,
        page_id=page_id,
        commit=payload.commit,
    )
    return _write_response(page, lint, commit)


@router.post("/reindex")
async def reindex_wiki(
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    await _wiki(request).sync(db)
    return {"status": "ok"}


@router.get("/lint")
async def lint_wiki(
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
) -> dict[str, Any]:
    return await _wiki(request).lint()
