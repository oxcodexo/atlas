"""Hybrid source and wiki search over the HTTP API.

The retrieval queries and payload helpers live in ``atlas.retrieval`` so the
MCP read surface applies the same sensitivity and ranking rules. This router
owns request validation, query embedding, and the response envelope.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.api.common import actor_name
from atlas.api.deps import get_current_session, get_db
from atlas.config import Settings
from atlas.embeddings import EmbeddingError, EmbeddingService
from atlas.errors import ApiError
from atlas.formats import SourceFormat
from atlas.models import AuthSession, Chunk, Source, WikiPage
from atlas.retrieval import (
    Candidate,
    Diagnostic,
    choose_snippet,
    fts_chunk_statement,
    fts_wiki_statement,
    plain_snippet,
    ranked_payloads,
    source_payload,
    source_signals,
    vector_chunk_statement,
    vector_wiki_statement,
    wiki_evidence,
    wiki_payload,
    wiki_signals,
)
from atlas.scopes import Course, SourceKind
from atlas.search import reciprocal_rank_fusion

logger = logging.getLogger("atlas.api.search")

router = APIRouter(prefix="/api/search", tags=["search"])


def _empty_query_error() -> ApiError:
    return ApiError(
        "search.empty_query",
        "Enter a search term.",
        status_code=400,
    )


@router.get("")
async def hybrid_search(
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
    db: Annotated[AsyncSession, Depends(get_db)],
    q: Annotated[str | None, Query(max_length=200)] = None,
    course: Course | None = None,
    kind: SourceKind | None = None,
    format_filter: Annotated[SourceFormat | None, Query(alias="format")] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> dict[str, Any]:
    settings: Settings = request.app.state.settings
    term = (q or "").strip()
    if not term:
        raise _empty_query_error()

    embedding: EmbeddingService | None = getattr(request.app.state, "embedding", None)
    model = await embedding.active_model(db) if embedding is not None else settings.embedding_model
    candidate_limit = max(settings.hybrid_candidate_limit, limit)
    degraded_error: Diagnostic | None = None
    query_vector: list[float] | None = None

    chunk_vector_rows: list[Any] = []
    wiki_vector_rows: list[Any] = []
    if embedding is None:
        degraded_error = Diagnostic(
            "embedding.unavailable",
            "Semantic search is unavailable right now.",
        )
    else:
        try:
            indexed = await embedding.count_indexed(db, model=model)
            if indexed == 0:
                degraded_error = Diagnostic(
                    "embedding.index_empty",
                    "No semantic index is available yet.",
                )
            else:
                vectors = await embedding.embed_texts(
                    db,
                    [term],
                    model=model,
                    expected_dimension=await embedding.active_dimension(db),
                    actor=await actor_name(db, session),
                )
                query_vector = vectors[0]
        except EmbeddingError as exc:
            degraded_error = Diagnostic(exc.code, exc.message, exc.params)
        except Exception:
            logger.exception("query embedding failed")
            await db.rollback()
            degraded_error = Diagnostic(
                "embedding.unavailable",
                "Semantic search is unavailable right now.",
            )

    if query_vector is not None:
        try:
            chunk_vector_result = await db.execute(
                vector_chunk_statement(
                    query_vector,
                    model=model,
                    max_distance=settings.hybrid_max_cosine_distance,
                    course=course,
                    kind=kind,
                    format_filter=format_filter,
                    limit=candidate_limit,
                )
            )
            chunk_vector_rows = list(chunk_vector_result.all())
            wiki_vector_result = await db.execute(
                vector_wiki_statement(
                    query_vector,
                    model=model,
                    max_distance=settings.hybrid_max_cosine_distance,
                    course=course,
                    limit=candidate_limit,
                )
            )
            wiki_vector_rows = list(wiki_vector_result.all())
        except Exception:
            logger.exception("vector search failed")
            degraded_error = Diagnostic(
                "embedding.index_unavailable",
                "Semantic search could not read its index.",
            )
            await db.rollback()
            chunk_vector_rows = []
            wiki_vector_rows = []

    chunk_fts_rows = (
        await db.execute(
            fts_chunk_statement(
                term,
                course=course,
                kind=kind,
                format_filter=format_filter,
                limit=candidate_limit,
                include_sensitive=True,
            )
        )
    ).all()
    wiki_fts_rows = (
        await db.execute(fts_wiki_statement(term, course=course, limit=candidate_limit))
    ).all()

    candidates: dict[str, Candidate] = {}
    chunk_fts_keys: list[str] = []
    wiki_fts_keys: list[str] = []
    chunk_vector_keys: list[str] = []
    wiki_vector_keys: list[str] = []

    for row in chunk_fts_rows:
        chunk = cast(Chunk, row[0])
        source = cast(Source, row[1])
        key = f"chunk:{chunk.id}"
        candidate = candidates.get(key)
        if candidate is None:
            snippet = choose_snippet(
                chunk.text,
                term,
                french_snippet=cast(str | None, row[3]),
                english_snippet=cast(str | None, row[4]),
                french_match=bool(row[5]),
                english_match=bool(row[6]),
                french_rank=float(row[7]),
                english_rank=float(row[8]),
            )
            candidate = Candidate(
                key=key,
                result_type="source",
                payload=source_payload(chunk, source, snippet=snippet, settings=settings),
                signals=source_signals(source),
            )
            candidates[key] = candidate
        candidate.matched_by.add("fulltext")
        chunk_fts_keys.append(key)

    for row in wiki_fts_rows:
        page = cast(WikiPage, row[0])
        key = f"wiki:{page.id}"
        candidate = candidates.get(key)
        if candidate is None:
            snippet = choose_snippet(
                f"{page.title}\n\n{page.body}",
                term,
                french_snippet=cast(str | None, row[2]),
                english_snippet=cast(str | None, row[3]),
                french_match=bool(row[4]),
                english_match=bool(row[5]),
                french_rank=float(row[6]),
                english_rank=float(row[7]),
            )
            candidate = Candidate(
                key=key,
                result_type="wiki",
                payload=wiki_payload(
                    page,
                    snippet=snippet,
                    evidence=await wiki_evidence(db, page.id, settings),
                    settings=settings,
                ),
                signals=wiki_signals(page),
            )
            candidates[key] = candidate
        candidate.matched_by.add("fulltext")
        wiki_fts_keys.append(key)

    for row in chunk_vector_rows:
        chunk = cast(Chunk, row[0])
        source = cast(Source, row[1])
        key = f"chunk:{chunk.id}"
        candidate = candidates.get(key)
        if candidate is None:
            candidate = Candidate(
                key=key,
                result_type="source",
                payload=source_payload(
                    chunk,
                    source,
                    snippet=plain_snippet(chunk.text, term),
                    settings=settings,
                ),
                signals=source_signals(source),
            )
            candidates[key] = candidate
        candidate.matched_by.add("vector")
        chunk_vector_keys.append(key)

    for row in wiki_vector_rows:
        page = cast(WikiPage, row[0])
        key = f"wiki:{page.id}"
        candidate = candidates.get(key)
        if candidate is None:
            candidate = Candidate(
                key=key,
                result_type="wiki",
                payload=wiki_payload(
                    page,
                    snippet=plain_snippet(f"{page.title}\n\n{page.body}", term),
                    evidence=await wiki_evidence(db, page.id, settings),
                    settings=settings,
                ),
                signals=wiki_signals(page),
            )
            candidates[key] = candidate
        candidate.matched_by.add("vector")
        wiki_vector_keys.append(key)

    fused = reciprocal_rank_fusion(
        [
            chunk_fts_keys,
            chunk_vector_keys,
            wiki_fts_keys,
            wiki_vector_keys,
        ],
        k=settings.hybrid_rrf_k,
    )
    now = datetime.now(UTC)
    items = ranked_payloads(candidates, fused, now=now, limit=limit)

    return {
        "query": term,
        "degraded": degraded_error is not None,
        "degraded_reason": degraded_error.code if degraded_error is not None else None,
        "degraded_error": degraded_error.as_dict() if degraded_error is not None else None,
        "embedding_model": model,
        "items": items,
    }


@router.get("/sources")
async def search_sources(
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
    db: Annotated[AsyncSession, Depends(get_db)],
    q: Annotated[str | None, Query(max_length=200)] = None,
    course: Course | None = None,
    kind: SourceKind | None = None,
    format_filter: Annotated[SourceFormat | None, Query(alias="format")] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> dict[str, Any]:
    settings: Settings = request.app.state.settings
    term = (q or "").strip()
    if not term:
        raise _empty_query_error()

    rows = (
        await db.execute(
            fts_chunk_statement(
                term,
                course=course,
                kind=kind,
                format_filter=format_filter,
                limit=limit,
                include_sensitive=True,
            )
        )
    ).all()
    items: list[dict[str, Any]] = []
    for row in rows:
        chunk = cast(Chunk, row[0])
        source = cast(Source, row[1])
        score = cast(float, row[2])
        snippet = choose_snippet(
            chunk.text,
            term,
            french_snippet=cast(str | None, row[3]),
            english_snippet=cast(str | None, row[4]),
            french_match=bool(row[5]),
            english_match=bool(row[6]),
            french_rank=float(row[7]),
            english_rank=float(row[8]),
        )
        payload = source_payload(chunk, source, snippet=snippet, settings=settings)
        payload.pop("result_type", None)
        payload.pop("result_id", None)
        payload.pop("status", None)
        items.append({**payload, "score": float(score)})
    return {"query": term, "items": items}
