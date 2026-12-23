"""Resolution of wiki evidence into working source-viewer citations.

Evidence is stored as plain frontmatter (source id, page, quote, bbox) so the
Markdown wiki stays portable. This module is the single place that turns those
records into a citation anchor, and that decides whether a record still points
at a readable source page.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote as url_quote

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.chunking import WHOLE_PAGE_BBOX
from atlas.models import Source, SourcePage


@dataclass(frozen=True)
class EvidenceRecord:
    source_id: str
    page: int | None
    quote: str
    bbox: list[float]


@dataclass
class ResolvedEvidence:
    source_id: str
    page: int | None
    quote: str
    bbox: list[float]
    resolved: bool
    issues: list[dict[str, Any]] = field(default_factory=list)
    source: Source | None = None
    source_page: SourcePage | None = None
    citation_anchor: str | None = None
    citation_url: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "page": self.page,
            "quote": self.quote,
            "bbox": self.bbox,
            "resolved": self.resolved,
            "issues": self.issues,
            "citation_anchor": self.citation_anchor,
            "citation_url": self.citation_url,
            "source": _source_payload(self.source),
            "source_page_id": str(self.source_page.id) if self.source_page else None,
        }


def normalize_text(value: str | None) -> str:
    return " ".join((value or "").split())


def format_bbox(bbox: Sequence[float]) -> str:
    def number(value: float) -> str:
        return f"{float(value):.4f}".rstrip("0").rstrip(".")

    return ",".join(number(value) for value in bbox)


def citation_anchor(source_id: str, page_number: int, bbox: Sequence[float]) -> str:
    return f"/sources/{url_quote(source_id, safe='')}?page={page_number}&bbox={format_bbox(bbox)}"


def has_valid_bbox(bbox: object) -> bool:
    return (
        isinstance(bbox, list)
        and len(bbox) == 4
        and all(isinstance(value, int | float) and not isinstance(value, bool) for value in bbox)
    )


def expected_evidence_pages(frontmatter: dict[str, Any]) -> list[int]:
    raw = frontmatter.get("source_pages")
    if isinstance(raw, list):
        return sorted(
            {
                value
                for value in raw
                if isinstance(value, int) and not isinstance(value, bool) and value > 0
            }
        )
    count = frontmatter.get("source_page_count")
    if isinstance(count, int) and not isinstance(count, bool) and count > 0:
        return list(range(1, count + 1))
    return []


def quote_found(page: SourcePage, quote: str) -> bool:
    needle = normalize_text(quote).casefold()
    if not needle:
        return False
    candidates = [page.text, page.markdown]
    for block in page.blocks or []:
        if isinstance(block, dict):
            candidates.append(str(block.get("text") or ""))
            candidates.append(str(block.get("markdown") or ""))
    return any(needle in normalize_text(candidate).casefold() for candidate in candidates)


def _source_payload(source: Source | None) -> dict[str, Any] | None:
    if source is None:
        return None
    return {
        "id": str(source.id),
        "course": source.course,
        "kind": source.kind,
        "title": source.title,
        "filename": source.filename,
        "version": source.version,
        "status": source.status,
    }


def _unavailable_citation(citation: dict[str, Any]) -> dict[str, Any]:
    issues = citation.get("issues")
    issue_list = list(issues) if isinstance(issues, list) else []
    if not any(
        isinstance(issue, dict) and issue.get("code") == "evidence.source_not_found"
        for issue in issue_list
    ):
        issue_list.append(
            {
                "code": "evidence.source_not_found",
                "message": "The cited source was permanently deleted.",
                "details": {"source_id": str(citation.get("source_id"))},
            }
        )
    return {
        **citation,
        "resolved": False,
        "citation_anchor": None,
        "citation_url": None,
        "source": None,
        "source_page_id": None,
        "issues": issue_list,
    }


class CitationSnapshotResolver:
    """Render stored citation snapshots with deleted sources unavailable.

    Snapshots stay untouched in the database. Read paths pass stored citation
    lists through this resolver so purged sources lose links and anchors without
    rewriting historical attempts or review proposals.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self._missing: dict[str, bool] = {}

    async def degrade(self, raw_citations: Any) -> Any:
        if not isinstance(raw_citations, list):
            return raw_citations
        citations: list[Any] = [
            dict(item) if isinstance(item, dict) else item for item in raw_citations
        ]
        candidate_ids = {
            str(item.get("source_id") or "")
            for item in citations
            if isinstance(item, dict) and item.get("source_id") and "resolved" in item
        }
        await self._load(candidate_ids)
        degraded: list[Any] = []
        for item in citations:
            if isinstance(item, dict):
                source_id = str(item.get("source_id") or "")
                if "resolved" in item and self._missing.get(source_id):
                    degraded.append(_unavailable_citation(item))
                    continue
            degraded.append(item)
        return degraded

    async def _load(self, source_ids: set[str]) -> None:
        pending = [source_id for source_id in source_ids if source_id not in self._missing]
        if not pending:
            return
        known: dict[uuid.UUID, str] = {}
        for source_id in pending:
            try:
                known[uuid.UUID(source_id)] = source_id
            except ValueError:
                self._missing[source_id] = True
        if not known:
            return
        existing = {
            str(value)
            for value in await self.session.scalars(
                select(Source.id).where(Source.id.in_(list(known)))
            )
        }
        for parsed, source_id in known.items():
            self._missing[source_id] = str(parsed) not in existing


def _issue(code: str, message: str, **details: Any) -> dict[str, Any]:
    return {"code": code, "message": message, "details": details}


class EvidenceResolver:
    """Resolve evidence records against the current source tables."""

    def __init__(self, session: AsyncSession, *, public_base_url: str = "") -> None:
        self.session = session
        self.public_base_url = public_base_url.rstrip("/")
        self._sources: dict[str, Source | None] = {}
        self._pages: dict[tuple[str, int | None], SourcePage | None] = {}

    async def resolve_many(self, records: Sequence[EvidenceRecord]) -> list[ResolvedEvidence]:
        return [await self.resolve(record) for record in records]

    async def resolve(self, record: EvidenceRecord) -> ResolvedEvidence:
        issues: list[dict[str, Any]] = []
        bbox = (
            [float(value) for value in record.bbox]
            if has_valid_bbox(record.bbox)
            else list(WHOLE_PAGE_BBOX)
        )
        if not has_valid_bbox(record.bbox):
            issues.append(
                _issue(
                    "evidence.missing_bbox",
                    "The evidence record has no usable bounding box.",
                )
            )
        if record.page is None or record.page < 1:
            issues.append(
                _issue(
                    "evidence.missing_page",
                    "The evidence record has no source page number.",
                )
            )

        source = await self._source(record.source_id)
        page: SourcePage | None = None
        if source is None:
            issues.append(
                _issue(
                    "evidence.source_not_found",
                    "The cited source does not exist.",
                    source_id=record.source_id,
                )
            )
        elif record.page is not None:
            page = await self._page(source.id, record.page)
            if page is None:
                issues.append(
                    _issue(
                        "evidence.page_not_found",
                        "The cited source page does not exist.",
                        source_id=record.source_id,
                        page=record.page,
                    )
                )
            elif not quote_found(page, record.quote):
                issues.append(
                    _issue(
                        "evidence.quote_not_found",
                        "The quoted text is not present on the cited source page.",
                        source_id=record.source_id,
                        page=record.page,
                    )
                )

        # A quote mismatch is a data warning, not a dead link: the source page
        # and bbox are still enough for the viewer to open and highlight.
        resolved = source is not None and record.page is not None and page is not None
        anchor: str | None = None
        absolute: str | None = None
        if resolved and record.page is not None:
            anchor = citation_anchor(record.source_id, record.page, bbox)
            absolute = f"{self.public_base_url}{anchor}" if self.public_base_url else anchor
        return ResolvedEvidence(
            source_id=record.source_id,
            page=record.page,
            quote=record.quote,
            bbox=bbox,
            resolved=resolved,
            issues=issues,
            source=source,
            source_page=page,
            citation_anchor=anchor,
            citation_url=absolute,
        )

    async def _source(self, source_id: str) -> Source | None:
        if source_id in self._sources:
            return self._sources[source_id]
        try:
            parsed = uuid.UUID(source_id)
        except (TypeError, ValueError):
            self._sources[source_id] = None
            return None
        source = await self.session.get(Source, parsed)
        self._sources[source_id] = source
        return source

    async def _page(self, source_id: uuid.UUID, page_number: int) -> SourcePage | None:
        key = (str(source_id), page_number)
        if key in self._pages:
            return self._pages[key]
        page = await self.session.scalar(
            select(SourcePage).where(
                SourcePage.source_id == source_id,
                SourcePage.page_number == page_number,
            )
        )
        self._pages[key] = page
        return page
