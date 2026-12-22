"""Shared visibility filtering for course-only wiki and progress surfaces.

Wiki pages linked to ``personal`` or ``restricted`` sources, or carrying a
sensitive frontmatter value, are local-only. The MCP wiki tools and the
progress/mastery service share these helpers so every snapshot applies the
same fail-closed boundary.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Text, and_, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.models import QuizAttempt, Source, WikiEvidence
from atlas.models import WikiPage as WikiPageRow
from atlas.sensitivity import (
    COURSE_SENSITIVITY,
    SENSITIVE,
    frontmatter_sensitivity,
    is_sensitive,
)
from atlas.wiki import WikiPageRecord


def visible_wiki_clause() -> Any:
    """SQL pre-filter for sensitive source links and evidence."""

    return and_(
        WikiPageRow.status != "withdrawn",
        ~func.coalesce(func.lower(WikiPageRow.frontmatter["sensitivity"].astext), "").in_(
            SENSITIVE
        ),
        ~exists(
            select(Source.id).where(
                func.cast(Source.id, Text) == WikiPageRow.frontmatter["source_id"].astext,
                Source.sensitivity != COURSE_SENSITIVITY,
            )
        ),
        ~exists(
            select(WikiEvidence.id)
            .join(
                Source,
                func.cast(Source.id, Text) == WikiEvidence.source_ref,
            )
            .where(
                WikiEvidence.page_id == WikiPageRow.id,
                Source.sensitivity != COURSE_SENSITIVITY,
            )
        ),
    )


async def sensitive_source_ids(session: AsyncSession) -> set[str]:
    rows = await session.scalars(select(Source.id).where(Source.sensitivity != COURSE_SENSITIVITY))
    return {str(value) for value in rows}


async def sensitive_evidence_pages(session: AsyncSession, sensitive_ids: set[str]) -> set[str]:
    if not sensitive_ids:
        return set()
    rows = await session.scalars(
        select(WikiEvidence.page_id).where(WikiEvidence.source_ref.in_(sensitive_ids))
    )
    return set(rows)


def referenced_source_ids(page: WikiPageRecord | WikiPageRow) -> set[str]:
    frontmatter = page.frontmatter or {}
    refs: set[str] = set()
    source_id = frontmatter.get("source_id")
    if isinstance(source_id, str):
        refs.add(source_id)
    sources = frontmatter.get("sources")
    if isinstance(sources, list):
        for item in sources:
            if isinstance(item, dict):
                reference = item.get("source_id")
                if isinstance(reference, str):
                    refs.add(reference)
    return refs


def page_frontmatter_visible(page: WikiPageRecord | WikiPageRow, sensitive_ids: set[str]) -> bool:
    frontmatter = page.frontmatter or {}
    if is_sensitive(frontmatter_sensitivity(frontmatter)):
        return False
    return not (referenced_source_ids(page) & sensitive_ids)


def page_visible(
    page: WikiPageRecord | WikiPageRow,
    *,
    sensitive_ids: set[str],
    sensitive_pages: set[str],
) -> bool:
    if page.status == "withdrawn":
        return False
    return page.id not in sensitive_pages and page_frontmatter_visible(page, sensitive_ids)


async def filter_visible_pages(
    session: AsyncSession, pages: list[WikiPageRow]
) -> list[WikiPageRow]:
    sensitive_ids = await sensitive_source_ids(session)
    sensitive_pages = await sensitive_evidence_pages(session, sensitive_ids)
    return [
        page
        for page in pages
        if page_visible(page, sensitive_ids=sensitive_ids, sensitive_pages=sensitive_pages)
    ]


async def visible_page_ids(session: AsyncSession) -> set[str]:
    return set((await load_page_visibility(session)).visible_page_ids)


@dataclass(frozen=True)
class PageVisibility:
    """Resolved page visibility for one snapshot."""

    visible_page_ids: frozenset[str]
    hidden_page_ids: frozenset[str]

    def is_hidden(self, page_id: str) -> bool:
        return page_id in self.hidden_page_ids


async def load_page_visibility(session: AsyncSession) -> PageVisibility:
    """Load page visibility once for a multi-concept snapshot."""

    sensitive_ids = await sensitive_source_ids(session)
    sensitive_pages = await sensitive_evidence_pages(session, sensitive_ids)
    pages = list(await session.scalars(select(WikiPageRow)))
    visible: set[str] = set()
    hidden: set[str] = set()
    for page in pages:
        if page_visible(page, sensitive_ids=sensitive_ids, sensitive_pages=sensitive_pages):
            visible.add(page.id)
        else:
            hidden.add(page.id)
    return PageVisibility(
        visible_page_ids=frozenset(visible),
        hidden_page_ids=frozenset(hidden),
    )


def attempt_is_hidden(
    attempt: QuizAttempt | Mapping[str, Any],
    visibility: PageVisibility,
) -> bool:
    """Whether an attempt's concept snapshots include any hidden page."""

    if isinstance(attempt, Mapping):
        concept_ids = attempt.get("concept_ids") or []
        answers = attempt.get("answers") or []
    else:
        concept_ids = attempt.concept_ids or []
        answers = attempt.answers or []
    if any(visibility.is_hidden(str(concept_id)) for concept_id in concept_ids):
        return True
    for answer in answers:
        if not isinstance(answer, Mapping):
            continue
        if any(
            visibility.is_hidden(str(concept_id)) for concept_id in answer.get("concept_ids") or []
        ):
            return True
    return False
