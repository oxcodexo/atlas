"""Wiki browse, search, read, note editing, review, and lint endpoints."""

from __future__ import annotations

import logging
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.api.common import actor_name, refresh_embedding
from atlas.api.deps import get_current_session, get_db, require_session_csrf
from atlas.drafting import DraftingService
from atlas.embeddings import EmbeddingService
from atlas.language import UserLanguage, ui_language_or_default
from atlas.models import AuthSession, User
from atlas.review import ReviewService
from atlas.scopes import Course
from atlas.wiki import WikiPageRecord, WikiService, page_dict

PageType = Literal["concept", "source", "synthesis", "report", "note"]
WikiStatus = Literal["draft", "approved", "deprecated", "withdrawn"]

logger = logging.getLogger("atlas.api.wiki")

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


class ConceptDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course: Course
    topic: str = Field(min_length=1, max_length=300)
    language: UserLanguage | None = None
    exam_critical: bool = False


def _wiki(request: Request) -> WikiService:
    service: WikiService = request.app.state.wiki
    return service


def _embedding(request: Request) -> EmbeddingService:
    service: EmbeddingService = request.app.state.embedding
    return service


def _review(request: Request) -> ReviewService:
    return ReviewService(request.app.state.settings, _wiki(request))


def _page_payload(
    page: WikiPageRecord,
    links: dict[str, str],
    deleted_links: list[str],
) -> dict[str, Any]:
    return {**page_dict(page, links=links), "deleted_links": deleted_links}


async def _write_response(
    service: WikiService,
    page: WikiPageRecord,
    lint: dict[str, Any],
    commit: str | None,
) -> dict[str, Any]:
    _, links, deleted_links = await service.get_page_detail(page.id)
    return {
        "page": _page_payload(page, links, deleted_links),
        "lint": lint,
        "commit": commit,
    }


@router.post("/notes", status_code=201)
async def create_note(
    payload: NoteCreate,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    actor = await actor_name(db, session)
    service = _wiki(request)
    page, lint, commit = await service.create_note(
        db,
        actor=actor,
        course=payload.course,
        title=payload.title,
        body=payload.body,
        tags=payload.tags,
        concepts=payload.concepts,
    )
    return await _write_response(service, page, lint, commit)


@router.post("/concepts/draft", status_code=201)
async def draft_concept(
    payload: ConceptDraftRequest,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    actor = await actor_name(db, session)
    user = await db.get(User, session.user_id)
    service = _wiki(request)
    drafting = DraftingService(
        request.app.state.settings,
        service,
        _review(request),
        http_transport=request.app.state.router_transport,
    )
    result = await drafting.draft_concept(
        db,
        actor=actor,
        course=payload.course,
        topic=payload.topic,
        requested_language=payload.language,
        ui_language=ui_language_or_default(user.language if user is not None else None),
        exam_critical=payload.exam_critical,
    )
    response = await _write_response(service, result.page, result.lint, result.commit)
    response.update(
        {
            "language": result.language,
            "language_source": result.language_source,
            "review_item": result.review_item,
            "evidence": [item.as_dict() for item in result.evidence],
        }
    )
    return response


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
    page, links, deleted_links = await _wiki(request).get_page_detail(page_id)
    return {"page": _page_payload(page, links, deleted_links)}


@router.put("/pages/{page_id}")
async def update_page(
    page_id: str,
    payload: PageUpdate,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    actor = await actor_name(db, session)
    service = _wiki(request)
    page, lint, commit = await service.update_page(
        db,
        actor=actor,
        page_id=page_id,
        title=payload.title,
        body=payload.body,
        tags=payload.tags,
        concepts=payload.concepts,
    )
    return await _write_response(service, page, lint, commit)


@router.post("/pages/{page_id}/approve")
async def approve_page(
    page_id: str,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    actor = await actor_name(db, session)
    service = _wiki(request)
    page, lint, commit, _item = await _review(request).approve_page_now(
        db,
        actor=actor,
        page_id=page_id,
    )
    await refresh_embedding(request, db, page.id)
    return await _write_response(service, page, lint, commit)


@router.post("/pages/{page_id}/deprecate")
async def deprecate_page(
    page_id: str,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    actor = await actor_name(db, session)
    service = _wiki(request)
    page, lint, commit = await service.review_page(
        db,
        actor=actor,
        page_id=page_id,
        status="deprecated",
    )
    await refresh_embedding(request, db, page.id)
    return await _write_response(service, page, lint, commit)


@router.get("/pages/{page_id}/history")
async def page_history(
    page_id: str,
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
) -> dict[str, Any]:
    items = await _wiki(request).history(page_id)
    return {"items": items}


@router.get("/pages/{page_id}/delete-impact")
async def page_delete_impact(
    page_id: str,
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await _wiki(request).delete_impact(db, page_id)


@router.delete("/pages/{page_id}")
async def delete_page(
    page_id: str,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    actor = await actor_name(db, session)
    return await _wiki(request).delete_page(
        db,
        actor=actor,
        page_id=page_id,
    )


@router.post("/pages/{page_id}/revert")
async def revert_page(
    page_id: str,
    payload: RevertRequest,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    actor = await actor_name(db, session)
    service = _wiki(request)
    page, lint, commit = await service.revert_page(
        db,
        actor=actor,
        page_id=page_id,
        commit=payload.commit,
    )
    return await _write_response(service, page, lint, commit)


@router.post("/reindex")
async def reindex_wiki(
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    service = _wiki(request)
    await service.sync(db)
    await service.withdraw_trashed_source_pages(db)
    embedding = _embedding(request)
    await embedding.purge_hidden_embeddings(db)
    pages = await embedding.eligible_wiki_pages(db)
    try:
        await embedding.sync_wiki_pages(
            db,
            pages,
            model=await embedding.active_model(db),
        )
    except Exception:
        logger.exception("wiki reindex embedding failed")
        await embedding.queue_missing_after_failure(db)
    return {"status": "ok"}


@router.get("/pages/{page_id}/evidence")
async def page_evidence(
    page_id: str,
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await _wiki(request).evidence(db, page_id)


@router.get("/lint")
async def lint_wiki(
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await _wiki(request).lint(db)


@router.get("/pages/{page_path:path}")
async def get_page_by_alias_path(
    page_path: str,
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
) -> dict[str, Any]:
    page, links, deleted_links = await _wiki(request).get_page_detail(page_path)
    return {"page": _page_payload(page, links, deleted_links)}
