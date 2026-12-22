"""Shared lexical and vector retrieval query builders.

The HTTP search router and the MCP read surface both rank the same source
chunks and wiki pages. Keeping the SQL, payload, and citation helpers here
means sensitivity filtering and ranking signals cannot drift between the two
boundaries.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.chunking import WHOLE_PAGE_BBOX
from atlas.config import Settings
from atlas.evidence import EvidenceRecord, EvidenceResolver, citation_anchor
from atlas.formats import (
    FORMAT_BY_MEDIA_TYPE,
    SourceFormat,
    format_for_media_type,
    media_types_for_format,
)
from atlas.models import (
    Chunk,
    ChunkEmbedding,
    Source,
    WikiEvidence,
    WikiPage,
    WikiPageEmbedding,
)
from atlas.scopes import Course, SourceKind
from atlas.search import RankingSignals, ranking_boost
from atlas.sensitivity import COURSE_SENSITIVITY
from atlas.serialization import source_summary

logger = logging.getLogger("atlas.retrieval")

HEADLINE_OPTIONS = "StartSel=<mark>, StopSel=</mark>, MaxWords=35, MinWords=15, MaxFragments=1"


@dataclass
class Candidate:
    key: str
    result_type: str
    payload: dict[str, Any]
    signals: RankingSignals
    matched_by: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class Diagnostic:
    """A user-facing code, parameters, and English fallback message."""

    code: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}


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


def plain_snippet(text: str, term: str) -> str:
    folded = text.casefold()
    positions = [
        position for token in term.split() if (position := folded.find(token.casefold())) >= 0
    ]
    start = max(0, (min(positions) if positions else 0) - 80)
    end = min(len(text), start + 240)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(text) else ""
    return f"{prefix}{text[start:end].strip()}{suffix}"


def choose_snippet(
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
        return plain_snippet(text, term)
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


def source_signals(source: Source) -> RankingSignals:
    return RankingSignals(
        status="approved" if source.status == "ready" else source.status,
        origin=_source_origin(source),
        exam_relevant=source.kind == "exam",
        updated_at=source.updated_at,
    )


def wiki_signals(page: WikiPage) -> RankingSignals:
    return RankingSignals(
        status=page.status,
        origin=page.origin,
        exam_relevant=_wiki_exam_relevant(page),
        updated_at=page.updated_at,
    )


def source_payload(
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


def wiki_payload(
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


def fts_chunk_statement(
    term: str,
    *,
    course: Course | None,
    kind: SourceKind | None,
    format_filter: SourceFormat | None,
    limit: int,
    include_sensitive: bool = False,
) -> Any:
    french_query = func.websearch_to_tsquery("french", term)
    english_query = func.websearch_to_tsquery("english", term)
    french_match = Chunk.tsv_french.op("@@")(french_query)
    english_match = Chunk.tsv_english.op("@@")(english_query)
    french_rank = func.ts_rank_cd(Chunk.tsv_french, french_query)
    english_rank = func.ts_rank_cd(Chunk.tsv_english, english_query)
    rank = func.greatest(french_rank, english_rank)

    # Agent-facing callers leave ``include_sensitive`` false. The authenticated
    # owner search sets it true so personal and restricted material remains
    # findable locally without ever entering the MCP surface. Sensitive chunks
    # are never embedded, so this only affects the full-text ranking.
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
            Source.trashed_at.is_(None),
            or_(french_match, english_match),
        )
    )
    if not include_sensitive:
        statement = statement.where(Source.sensitivity == COURSE_SENSITIVITY)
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


def fts_wiki_statement(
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
    ).where(
        WikiPage.status != "withdrawn",
        or_(french_match, english_match),
    )
    if course is not None:
        statement = statement.where(WikiPage.course == course)
    return statement.order_by(
        rank.desc(),
        WikiPage.updated_at.desc(),
        WikiPage.id,
    ).limit(limit)


def vector_chunk_statement(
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
            Source.trashed_at.is_(None),
            Source.sensitivity == COURSE_SENSITIVITY,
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


def vector_wiki_statement(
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


async def wiki_evidence(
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


def ranked_payloads(
    candidates: dict[str, Candidate],
    fused: dict[str, float],
    *,
    now: datetime,
    limit: int,
) -> list[dict[str, Any]]:
    """Apply the trust boost and return the top payloads with ranking metadata."""

    ranked: list[tuple[float, float, float, Candidate]] = []
    for key, rrf_score in fused.items():
        candidate = candidates.get(key)
        if candidate is None:  # pragma: no cover - defensive
            continue
        boost = ranking_boost(candidate.signals, now=now)
        ranked.append((rrf_score * (1.0 + boost), rrf_score, boost, candidate))
    ranked.sort(key=lambda item: (-item[0], item[3].key))
    return [
        {
            **candidate.payload,
            "score": score,
            "rrf_score": rrf_score,
            "boost": boost,
            "matched_by": sorted(candidate.matched_by),
        }
        for score, rrf_score, boost, candidate in ranked[:limit]
    ]
