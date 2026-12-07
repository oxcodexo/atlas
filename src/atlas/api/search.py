"""Full-text source search over ingested chunks.

Every chunk carries generated French and English ``tsvector`` columns, so the
same query can match either language without translating the source. Ranking is
lexical only until embeddings arrive; the response shape already carries the
citation anchor the viewer needs.
"""

from __future__ import annotations

from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.api.deps import get_current_session, get_db
from atlas.api.sources import Course, SourceKind
from atlas.config import Settings
from atlas.errors import ApiError
from atlas.formats import (
    FORMAT_BY_MEDIA_TYPE,
    SourceFormat,
    format_for_media_type,
)
from atlas.models import AuthSession, Chunk, Source

router = APIRouter(prefix="/api/search", tags=["search"])

HEADLINE_OPTIONS = "StartSel=<mark>, StopSel=</mark>, MaxWords=35, MinWords=15, MaxFragments=1"
WHOLE_PAGE_BBOX = [0.0, 0.0, 1.0, 1.0]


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
        return statement.where(media_type.notin_(list(FORMAT_BY_MEDIA_TYPE)))
    media_types = [
        media for media, derived in FORMAT_BY_MEDIA_TYPE.items() if derived == source_format
    ]
    return statement.where(media_type.in_(media_types))


def _format_bbox(bbox: list[float]) -> str:
    def number(value: float) -> str:
        return f"{float(value):.4f}".rstrip("0").rstrip(".")

    return ",".join(number(value) for value in bbox)


def _citation(source: Source, chunk: Chunk, settings: Settings) -> tuple[str, str, list[float]]:
    bbox = [float(value) for value in chunk.bbox] if chunk.bbox else list(WHOLE_PAGE_BBOX)
    anchor = f"/sources/{source.id}?page={chunk.page_number}&bbox={_format_bbox(bbox)}"
    return anchor, f"{settings.public_base_url}{anchor}", bbox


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


def _source_summary(source: Source) -> dict[str, Any]:
    return {
        "id": str(source.id),
        "course": source.course,
        "kind": source.kind,
        "sensitivity": source.sensitivity,
        "title": source.title,
        "filename": source.filename,
        "media_type": source.media_type,
        "format": format_for_media_type(source.media_type),
        "version": source.version,
        "page_count": source.page_count,
        "status": source.status,
    }


@router.get("/sources")
@router.get("", include_in_schema=False)
async def search_sources(
    request: Request,
    session: Annotated[AuthSession, Depends(get_current_session)],
    db: Annotated[AsyncSession, Depends(get_db)],
    q: Annotated[str | None, Query(max_length=200)] = None,
    query_text: Annotated[str | None, Query(alias="query", max_length=200)] = None,
    course: Course | None = None,
    kind: SourceKind | None = None,
    format_filter: Annotated[SourceFormat | None, Query(alias="format")] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> dict[str, Any]:
    settings: Settings = request.app.state.settings
    term = (q or query_text or "").strip()
    if not term:
        raise _empty_query_error()

    french_query = func.websearch_to_tsquery("french", term)
    english_query = func.websearch_to_tsquery("english", term)
    french_match = Chunk.tsv_french.op("@@")(french_query)
    english_match = Chunk.tsv_english.op("@@")(english_query)
    french_rank = func.ts_rank_cd(Chunk.tsv_french, french_query)
    english_rank = func.ts_rank_cd(Chunk.tsv_english, english_query)
    rank = func.greatest(french_rank, english_rank)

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
        .where(Source.status == "ready")
        .where(or_(french_match, english_match))
    )
    if course is not None:
        statement = statement.where(Source.course == course)
    if kind is not None:
        statement = statement.where(Source.kind == kind)
    if format_filter is not None:
        statement = _apply_format_filter(statement, format_filter)

    statement = statement.order_by(
        rank.desc(),
        Source.created_at.desc(),
        Chunk.page_number,
        Chunk.chunk_index,
        Chunk.id,
    ).limit(limit)

    rows = (await db.execute(statement)).all()
    items: list[dict[str, Any]] = []
    for row in rows:
        chunk = cast(Chunk, row[0])
        source = cast(Source, row[1])
        score = cast(float, row[2])
        snippet_french = cast(str | None, row[3])
        snippet_english = cast(str | None, row[4])
        french_matched = cast(bool, row[5])
        english_matched = cast(bool, row[6])
        french_score = cast(float, row[7])
        english_score = cast(float, row[8])
        source_format = format_for_media_type(source.media_type)
        anchor, citation_url, bbox = _citation(source, chunk, settings)
        items.append(
            {
                "chunk_id": str(chunk.id),
                "chunk_index": chunk.chunk_index,
                "text": chunk.text,
                "snippet": _choose_snippet(
                    chunk.text,
                    term,
                    french_snippet=snippet_french,
                    english_snippet=snippet_english,
                    french_match=bool(french_matched),
                    english_match=bool(english_matched),
                    french_rank=float(french_score),
                    english_rank=float(english_score),
                ),
                "score": float(score),
                "page": chunk.page_number,
                "bbox": bbox,
                "citation_anchor": anchor,
                "citation_url": citation_url,
                "source_id": str(source.id),
                "course": source.course,
                "kind": source.kind,
                "format": source_format,
                "source": _source_summary(source),
            }
        )
    return {"query": term, "items": items}
