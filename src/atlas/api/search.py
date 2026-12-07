"""Hybrid source and wiki search.

PostgreSQL is the retrieval engine. Every chunk and wiki page carries generated
French and English ``tsvector`` columns for lexical recall; approved pages also
carry pgvector embeddings for paraphrase recall. The two rankings are fused with
reciprocal rank fusion, then a small trust and recency boost reorders results
that are already relevant. Sensitivity is filtered before ranking, and an
embedding failure degrades the response to full-text only with an explicit flag.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.api.deps import get_current_session, get_db
from atlas.api.sources import Course, SourceKind
from atlas.chunking import WHOLE_PAGE_BBOX
from atlas.config import Settings
from atlas.embeddings import EmbeddingError, EmbeddingService
from atlas.errors import ApiError
from atlas.evidence import EvidenceRecord, EvidenceResolver, citation_anchor
from atlas.formats import (
    FORMAT_BY_MEDIA_TYPE,
    SourceFormat,
    format_for_media_type,
    media_types_for_format,
)
from atlas.models import (
    AuthSession,
    Chunk,
    ChunkEmbedding,
    Source,
    WikiEvidence,
    WikiPage,
    WikiPageEmbedding,
)
from atlas.search import RankingSignals, ranking_boost, reciprocal_rank_fusion
from atlas.serialization import source_summary

logger = logging.getLogger("atlas.api.search")

router = APIRouter(prefix="/api/search", tags=["search"])

HEADLINE_OPTIONS = "StartSel=<mark>, StopSel=</mark>, MaxWords=35, MinWords=15, MaxFragments=1"


@dataclass
class _Candidate:
    key: str
    result_type: str
    payload: dict[str, Any]
    signals: RankingSignals
    matched_by: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class _Diagnostic:
    """A user-facing code, parameters, and English fallback message."""

    code: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}


def _empty_query_error() -> ApiError:
    return ApiError(
        "search.empty_query",
        "Enter a search term.",
        status_code=400,
    )


def _normalized_media_type() -> Any:
    return func.lower(func.trim(func.split_part(Source.media_type, ";", 1)))


def _apply_format_filter(statement: Any, source_format: SourceFormat) -> Any:
    media_type = _normalized_media_type()
    if source_format == "other":
        return statement.where(media_type.notin_(tuple(FORMAT_BY_MEDIA_TYPE)))
    return statement.where(media_type.in_(media_types_for_format(source_format)))


def _citation(source: Source, chunk: Chunk, settings: Settings) -> tuple[str, str, list[float]]:
    bbox = [float(value) for value in chunk.bbox] if chunk.bbox else list(WHOLE_PAGE_BBOX)
    anchor = citation_anchor(str(source.id), chunk.page_number, bbox)
    return anchor, f"{settings.public_base_url}{anchor}", bbox


def _evidence_source(source: Source) -> dict[str, Any]:
    return {
        "id": str(source.id),
        "course": source.course,
        "kind": source.kind,
        "title": source.title,
        "filename": source.filename,
        "version": source.version,
        "status": source.status,
    }


def _source_evidence(
    chunk: Chunk,
    source: Source,
    *,
    anchor: str,
    citation_url: str,
    bbox: list[float],
) -> list[dict[str, Any]]:
    return [
        {
            "source_id": str(source.id),
            "page": chunk.page_number,
            "quote": chunk.text,
            "bbox": bbox,
            "resolved": True,
            "issues": [],
            "citation_anchor": anchor,
            "citation_url": citation_url,
            "source": _evidence_source(source),
            "source_page_id": None,
        }
    ]


def _plain_snippet(text: str, term: str) -> str:
    folded = text.casefold()
    positions = [
        position for token in term.split() if (position := folded.find(token.casefold())) >= 0
    ]
    start = max(0, (min(positions) if positions else 0) - 80)
    end = min(len(text), start + 240)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(text) else ""
    return f"{prefix}{text[start:end].strip()}{suffix}"


def _choose_snippet(
    text: str,
    term: str,
    *,
    french_snippet: str | None,
    english_snippet: str | None,
    french_match: bool,
    english_match: bool,
    french_rank: float,
    english_rank: float,
) -> str:
    if french_match and (not english_match or french_rank >= english_rank):
        snippet = french_snippet
    elif english_match:
        snippet = english_snippet
    else:
        snippet = None
    if not snippet or "<mark>" not in snippet:
        return _plain_snippet(text, term)
    return snippet


def _source_origin(source: Source) -> str:
    if source.kind == "external":
        return "external"
    if source.kind == "notes":
        return "student"
    return "official"


def _wiki_exam_relevant(page: WikiPage) -> bool:
    frontmatter = page.frontmatter or {}
    if frontmatter.get("exam_relevant") is True:
        return True
    tags = frontmatter.get("tags")
    return isinstance(tags, list) and "exam" in tags


def _source_signals(source: Source) -> RankingSignals:
    return RankingSignals(
        status="approved" if source.status == "ready" else source.status,
        origin=_source_origin(source),
        exam_relevant=source.kind == "exam",
        updated_at=source.updated_at,
    )


def _wiki_signals(page: WikiPage) -> RankingSignals:
    return RankingSignals(
        status=page.status,
        origin=page.origin,
        exam_relevant=_wiki_exam_relevant(page),
        updated_at=page.updated_at,
    )


def _source_payload(
    chunk: Chunk,
    source: Source,
    *,
    snippet: str,
    settings: Settings,
) -> dict[str, Any]:
    source_format = format_for_media_type(source.media_type)
    anchor, citation_url, bbox = _citation(source, chunk, settings)
    return {
        "result_type": "source",
        "result_id": f"chunk:{chunk.id}",
        "chunk_id": str(chunk.id),
        "chunk_index": chunk.chunk_index,
        "text": chunk.text,
        "snippet": snippet,
        "page": chunk.page_number,
        "bbox": bbox,
        "citation_anchor": anchor,
        "citation_url": citation_url,
        "source_id": str(source.id),
        "course": source.course,
        "kind": source.kind,
        "format": source_format,
        "status": source.status,
        "source": source_summary(source),
        "evidence": _source_evidence(
            chunk,
            source,
            anchor=anchor,
            citation_url=citation_url,
            bbox=bbox,
        ),
    }


def _wiki_payload(
    page: WikiPage,
    *,
    snippet: str,
    evidence: list[dict[str, Any]],
    settings: Settings,
) -> dict[str, Any]:
    anchor = f"/wiki/{page.id}"
    return {
        "result_type": "wiki",
        "result_id": f"wiki:{page.id}",
        "id": page.id,
        "course": page.course,
        "type": page.type,
        "title": page.title,
        "origin": page.origin,
        "ai_generated": page.ai_generated,
        "status": page.status,
        "path": page.path,
        "snippet": snippet,
        "citation_anchor": anchor,
        "citation_url": f"{settings.public_base_url}{anchor}",
        "evidence": evidence,
    }


def _fts_chunk_statement(
    term: str,
    *,
    course: Course | None,
    kind: SourceKind | None,
    format_filter: SourceFormat | None,
    limit: int,
) -> Any:
    french_query = func.websearch_to_tsquery("french", term)
    english_query = func.websearch_to_tsquery("english", term)
    french_match = Chunk.tsv_french.op("@@")(french_query)
    english_match = Chunk.tsv_english.op("@@")(english_query)
    french_rank = func.ts_rank_cd(Chunk.tsv_french, french_query)
    english_rank = func.ts_rank_cd(Chunk.tsv_english, english_query)
    rank = func.greatest(french_rank, english_rank)

    # Ticket 10 keeps personal and restricted sources out of shared search and
    # embeddings; owner-local retrieval arrives with a later ticket.
    statement = (
        select(
            Chunk,
            Source,
            rank.label("rank"),
            func.ts_headline("french", Chunk.text, french_query, HEADLINE_OPTIONS).label(
                "snippet_french"
            ),
            func.ts_headline("english", Chunk.text, english_query, HEADLINE_OPTIONS).label(
                "snippet_english"
            ),
            french_match.label("french_match"),
            english_match.label("english_match"),
            french_rank.label("french_rank"),
            english_rank.label("english_rank"),
        )
        .join(Source, Source.id == Chunk.source_id)
        .where(
            Source.status == "ready",
            Source.sensitivity == "course",
            or_(french_match, english_match),
        )
    )
    if course is not None:
        statement = statement.where(Source.course == course)
    if kind is not None:
        statement = statement.where(Source.kind == kind)
    if format_filter is not None:
        statement = _apply_format_filter(statement, format_filter)

    return statement.order_by(
        rank.desc(),
        Source.created_at.desc(),
        Chunk.page_number,
        Chunk.chunk_index,
        Chunk.id,
    ).limit(limit)


def _fts_wiki_statement(
    term: str,
    *,
    course: Course | None,
    limit: int,
) -> Any:
    french_query = func.websearch_to_tsquery("french", term)
    english_query = func.websearch_to_tsquery("english", term)
    french_match = WikiPage.tsv_french.op("@@")(french_query)
    english_match = WikiPage.tsv_english.op("@@")(english_query)
    french_rank = func.ts_rank_cd(WikiPage.tsv_french, french_query)
    english_rank = func.ts_rank_cd(WikiPage.tsv_english, english_query)
    rank = func.greatest(french_rank, english_rank)

    statement = select(
        WikiPage,
        rank.label("rank"),
        func.ts_headline("french", WikiPage.body, french_query, HEADLINE_OPTIONS).label(
            "snippet_french"
        ),
        func.ts_headline("english", WikiPage.body, english_query, HEADLINE_OPTIONS).label(
            "snippet_english"
        ),
        french_match.label("french_match"),
        english_match.label("english_match"),
        french_rank.label("french_rank"),
        english_rank.label("english_rank"),
    ).where(or_(french_match, english_match))
    if course is not None:
        statement = statement.where(WikiPage.course == course)
    return statement.order_by(
        rank.desc(),
        WikiPage.updated_at.desc(),
        WikiPage.id,
    ).limit(limit)


def _vector_chunk_statement(
    query_vector: list[float],
    *,
    model: str,
    max_distance: float,
    course: Course | None,
    kind: SourceKind | None,
    format_filter: SourceFormat | None,
    limit: int,
) -> Any:
    distance = ChunkEmbedding.embedding.cosine_distance(query_vector)
    statement = (
        select(Chunk, Source, distance.label("distance"))
        .join(ChunkEmbedding, ChunkEmbedding.chunk_id == Chunk.id)
        .join(Source, Source.id == Chunk.source_id)
        .where(
            ChunkEmbedding.model == model,
            Source.status == "ready",
            Source.sensitivity == "course",
            distance <= max_distance,
        )
    )
    if course is not None:
        statement = statement.where(Source.course == course)
    if kind is not None:
        statement = statement.where(Source.kind == kind)
    if format_filter is not None:
        statement = _apply_format_filter(statement, format_filter)
    return statement.order_by(distance, Chunk.id).limit(limit)


def _vector_wiki_statement(
    query_vector: list[float],
    *,
    model: str,
    max_distance: float,
    course: Course | None,
    limit: int,
) -> Any:
    distance = WikiPageEmbedding.embedding.cosine_distance(query_vector)
    statement = (
        select(WikiPage, distance.label("distance"))
        .join(WikiPageEmbedding, WikiPageEmbedding.page_id == WikiPage.id)
        .where(
            WikiPageEmbedding.model == model,
            WikiPage.status == "approved",
            distance <= max_distance,
        )
    )
    if course is not None:
        statement = statement.where(WikiPage.course == course)
    return statement.order_by(distance, WikiPage.id).limit(limit)


async def _wiki_evidence(
    session: AsyncSession,
    page_id: str,
    settings: Settings,
) -> list[dict[str, Any]]:
    rows = list(
        await session.scalars(
            select(WikiEvidence)
            .where(WikiEvidence.page_id == page_id)
            .order_by(WikiEvidence.position)
        )
    )
    if not rows:
        return []
    resolver = EvidenceResolver(session, public_base_url=settings.public_base_url)
    records = [
        EvidenceRecord(
            source_id=row.source_ref,
            page=row.page_number,
            quote=row.quote,
            bbox=[float(value) for value in row.bbox],
        )
        for row in rows
    ]
    return [item.as_dict() for item in await resolver.resolve_many(records)]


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
    degraded_error: _Diagnostic | None = None
    query_vector: list[float] | None = None

    chunk_vector_rows: list[Any] = []
    wiki_vector_rows: list[Any] = []
    if embedding is None:
        degraded_error = _Diagnostic(
            "embedding.unavailable",
            "Semantic search is unavailable right now.",
        )
    else:
        try:
            indexed = await embedding.count_indexed(db, model=model)
            if indexed == 0:
                degraded_error = _Diagnostic(
                    "embedding.index_empty",
                    "No semantic index is available yet.",
                )
            else:
                vectors = await embedding.embed_texts(
                    db,
                    [term],
                    model=model,
                    expected_dimension=await embedding.active_dimension(db),
                )
                query_vector = vectors[0]
        except EmbeddingError as exc:
            degraded_error = _Diagnostic(exc.code, exc.message, exc.params)
        except Exception:
            logger.exception("query embedding failed")
            await db.rollback()
            degraded_error = _Diagnostic(
                "embedding.unavailable",
                "Semantic search is unavailable right now.",
            )

    if query_vector is not None:
        try:
            chunk_vector_result = await db.execute(
                _vector_chunk_statement(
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
                _vector_wiki_statement(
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
            degraded_error = _Diagnostic(
                "embedding.index_unavailable",
                "Semantic search could not read its index.",
            )
            await db.rollback()
            chunk_vector_rows = []
            wiki_vector_rows = []

    chunk_fts_rows = (
        await db.execute(
            _fts_chunk_statement(
                term,
                course=course,
                kind=kind,
                format_filter=format_filter,
                limit=candidate_limit,
            )
        )
    ).all()
    wiki_fts_rows = (
        await db.execute(_fts_wiki_statement(term, course=course, limit=candidate_limit))
    ).all()

    candidates: dict[str, _Candidate] = {}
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
            snippet = _choose_snippet(
                chunk.text,
                term,
                french_snippet=cast(str | None, row[3]),
                english_snippet=cast(str | None, row[4]),
                french_match=bool(row[5]),
                english_match=bool(row[6]),
                french_rank=float(row[7]),
                english_rank=float(row[8]),
            )
            candidate = _Candidate(
                key=key,
                result_type="source",
                payload=_source_payload(chunk, source, snippet=snippet, settings=settings),
                signals=_source_signals(source),
            )
            candidates[key] = candidate
        candidate.matched_by.add("fulltext")
        chunk_fts_keys.append(key)

    for row in wiki_fts_rows:
        page = cast(WikiPage, row[0])
        key = f"wiki:{page.id}"
        candidate = candidates.get(key)
        if candidate is None:
            snippet = _choose_snippet(
                f"{page.title}\n\n{page.body}",
                term,
                french_snippet=cast(str | None, row[2]),
                english_snippet=cast(str | None, row[3]),
                french_match=bool(row[4]),
                english_match=bool(row[5]),
                french_rank=float(row[6]),
                english_rank=float(row[7]),
            )
            candidate = _Candidate(
                key=key,
                result_type="wiki",
                payload=_wiki_payload(
                    page,
                    snippet=snippet,
                    evidence=await _wiki_evidence(db, page.id, settings),
                    settings=settings,
                ),
                signals=_wiki_signals(page),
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
            candidate = _Candidate(
                key=key,
                result_type="source",
                payload=_source_payload(
                    chunk,
                    source,
                    snippet=_plain_snippet(chunk.text, term),
                    settings=settings,
                ),
                signals=_source_signals(source),
            )
            candidates[key] = candidate
        candidate.matched_by.add("vector")
        chunk_vector_keys.append(key)

    for row in wiki_vector_rows:
        page = cast(WikiPage, row[0])
        key = f"wiki:{page.id}"
        candidate = candidates.get(key)
        if candidate is None:
            candidate = _Candidate(
                key=key,
                result_type="wiki",
                payload=_wiki_payload(
                    page,
                    snippet=_plain_snippet(f"{page.title}\n\n{page.body}", term),
                    evidence=await _wiki_evidence(db, page.id, settings),
                    settings=settings,
                ),
                signals=_wiki_signals(page),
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
    ranked: list[tuple[float, float, float, _Candidate]] = []
    for key, rrf_score in fused.items():
        candidate = candidates.get(key)
        if candidate is None:  # pragma: no cover - defensive
            continue
        boost = ranking_boost(candidate.signals, now=now)
        ranked.append((rrf_score * (1.0 + boost), rrf_score, boost, candidate))
    ranked.sort(key=lambda item: (-item[0], item[3].key))

    items: list[dict[str, Any]] = []
    for score, rrf_score, boost, candidate in ranked[:limit]:
        items.append(
            {
                **candidate.payload,
                "score": score,
                "rrf_score": rrf_score,
                "boost": boost,
                "matched_by": sorted(candidate.matched_by),
            }
        )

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
            _fts_chunk_statement(
                term,
                course=course,
                kind=kind,
                format_filter=format_filter,
                limit=limit,
            )
        )
    ).all()
    items: list[dict[str, Any]] = []
    for row in rows:
        chunk = cast(Chunk, row[0])
        source = cast(Source, row[1])
        score = cast(float, row[2])
        snippet = _choose_snippet(
            chunk.text,
            term,
            french_snippet=cast(str | None, row[3]),
            english_snippet=cast(str | None, row[4]),
            french_match=bool(row[5]),
            english_match=bool(row[6]),
            french_rank=float(row[7]),
            english_rank=float(row[8]),
        )
        payload = _source_payload(chunk, source, snippet=snippet, settings=settings)
        payload.pop("result_type", None)
        payload.pop("result_id", None)
        payload.pop("status", None)
        items.append({**payload, "score": float(score)})
    return {"query": term, "items": items}
