"""Git-backed Markdown wiki.

The Markdown files are the source of truth. This module owns their layout,
frontmatter contract, generated indexes, lint, Git history, and the rebuildable
PostgreSQL index used for browse and search.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import posixpath
import re
import subprocess
import unicodedata
import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import unquote

import yaml
from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.chunking import WHOLE_PAGE_BBOX
from atlas.config import Settings
from atlas.evidence import (
    EvidenceRecord,
    EvidenceResolver,
    expected_evidence_pages,
    has_valid_bbox,
    normalize_text,
)
from atlas.formats import format_for_media_type
from atlas.models import (
    AuditLog,
    ConceptEdge,
    ReviewItem,
    Source,
    SourcePage,
    WikiEvidence,
    WikiLink,
    WikiPageEmbedding,
    utcnow,
)
from atlas.models import WikiPage as WikiPageRow
from atlas.scopes import COURSE_CODES
from atlas.sensitivity import COURSE_SENSITIVITY, may_leave_machine

logger = logging.getLogger("atlas.wiki")

WIKI_SCHEMA = "atlas/wiki/v1"
COURSE_TITLES = {
    "ada": "Python Programming & Data Structures",
    "euler": "Applied Mathematics for AI",
    "turing": "Foundations of AI and Machine Learning",
    "codd": "SQL & NoSQL Databases",
    "shannon": "Digital Literacy & AI Culture",
    "berners": "Web Development & Hybrid REST APIs",
}
PAGE_TYPES = ("concept", "source", "synthesis", "report", "note")
DELETABLE_PAGE_TYPES = ("note", "concept", "synthesis", "report")
COLLECTIONS = {
    "concept": "concepts",
    "source": "sources",
    "synthesis": "syntheses",
    "report": "reports",
    "note": "notes",
}
ORIGINS = ("official", "external", "student", "ai", "mixed")
STATUSES = ("draft", "approved", "deprecated", "withdrawn")
EVIDENCE_TYPES = ("concept", "source", "synthesis", "report")
OFFICIAL_SOURCE_KINDS = ("slides", "td", "exam", "external")
PAGE_ID_RE = re.compile(
    r"^(?P<course>[a-z]+)\.(?P<type>concept|source|synthesis|report|note)\."
    r"(?P<slug>[a-z0-9][a-z0-9-]*)$"
)
WIKI_LINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")
MARKDOWN_LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
COMMIT_RE = re.compile(r"^[0-9a-f]{7,64}$")
EXTERNAL_LINK_PREFIXES = ("http://", "https://", "mailto:", "tel:", "/", "#")


class WikiError(Exception):
    """Stable domain error translated by the API layer."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


class WikiNotFound(WikiError):
    def __init__(self, page_id: str) -> None:
        super().__init__(
            "wiki.page_not_found",
            "The requested wiki page was not found.",
            status_code=404,
            details={"page_id": page_id},
        )


class WikiValidationError(WikiError):
    def __init__(self, errors: list[str]) -> None:
        super().__init__(
            "wiki.invalid_page",
            "The wiki page is invalid.",
            status_code=422,
            details={"errors": errors},
        )
        self.errors = errors


class WikiPageLocked(WikiError):
    def __init__(self, page_id: str, status: str) -> None:
        super().__init__(
            "wiki.page_locked",
            "Approved, deprecated, and withdrawn pages cannot be edited directly.",
            status_code=409,
            details={"page_id": page_id, "status": status},
        )


class WikiNotEditable(WikiError):
    def __init__(self, page_id: str) -> None:
        super().__init__(
            "wiki.page_not_editable",
            "Only student notes can be edited in the normal editor.",
            status_code=403,
            details={"page_id": page_id},
        )


class WikiNotDeletable(WikiError):
    def __init__(self, page_id: str, page_type: str = "source") -> None:
        super().__init__(
            "wiki.source_page_not_deletable",
            "Generated source pages follow their source and cannot be deleted from the wiki.",
            status_code=409,
            details={"page_id": page_id, "type": page_type},
        )


class WikiConflict(WikiError):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(code, message, status_code=409, details=details)


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_value.lower()).strip("-")
    return slug[:60].strip("-") or "untitled"


def page_id_for(course: str, page_type: str, slug: str) -> str:
    return f"{course}.{page_type}.{slug}"


def page_path_for(course: str, page_type: str, slug: str) -> str:
    return f"{course}/{COLLECTIONS[page_type]}/{slug}.md"


def isoformat(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def json_safe(value: Any) -> Any:
    """Normalise YAML-native values so JSONB and JSON responses stay stable."""
    if isinstance(value, datetime):
        return isoformat(value)
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [json_safe(item) for item in value]
    return value


def parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


@dataclass(frozen=True)
class WikiPageRecord:
    id: str
    course: str
    type: str
    title: str
    origin: str
    ai_generated: bool
    status: str
    path: str
    body: str
    frontmatter: dict[str, Any]

    @property
    def reviewed_by(self) -> str | None:
        value = self.frontmatter.get("reviewed_by")
        return str(value) if value is not None else None

    @property
    def reviewed_at(self) -> datetime | None:
        return parse_datetime(self.frontmatter.get("reviewed_at"))

    @property
    def created_at(self) -> datetime | None:
        return parse_datetime(self.frontmatter.get("created_at"))

    @property
    def updated_at(self) -> datetime | None:
        return parse_datetime(self.frontmatter.get("updated_at"))

    @property
    def sources(self) -> list[dict[str, Any]]:
        value = self.frontmatter.get("sources")
        return value if isinstance(value, list) else []

    @property
    def concepts(self) -> list[str]:
        value = self.frontmatter.get("concepts")
        return [str(item) for item in value] if isinstance(value, list) else []

    @property
    def prerequisites(self) -> list[str]:
        value = self.frontmatter.get("prerequisites")
        return [str(item) for item in value] if isinstance(value, list) else []

    @property
    def tags(self) -> list[str]:
        value = self.frontmatter.get("tags")
        return [str(item) for item in value] if isinstance(value, list) else []

    @property
    def aliases(self) -> list[str]:
        value = self.frontmatter.get("aliases")
        return [str(item) for item in value] if isinstance(value, list) else []


@dataclass(frozen=True)
class InvalidPage:
    path: str
    message: str
    errors: tuple[str, ...]


def split_page_text(text: str) -> tuple[dict[str, Any], str]:
    if not text.startswith("---"):
        raise WikiValidationError(["frontmatter is missing"])
    parts = text.split("---\n", 2)
    if len(parts) != 3 or parts[0].strip():
        raise WikiValidationError(["frontmatter must be delimited by --- lines"])
    raw, body = parts[1], parts[2]
    try:
        loaded = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise WikiValidationError([f"frontmatter YAML is invalid: {exc}"]) from exc
    if not isinstance(loaded, dict):
        raise WikiValidationError(["frontmatter must be a mapping"])
    return loaded, body.lstrip("\n")


def render_page(frontmatter: dict[str, Any], body: str) -> str:
    yaml_text = yaml.safe_dump(
        frontmatter,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
    )
    return f"---\n{yaml_text}---\n\n{body.strip()}\n"


def page_content_hash(page: WikiPageRecord) -> str:
    return hashlib.sha256(render_page(page.frontmatter, page.body).encode("utf-8")).hexdigest()


def validate_frontmatter(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []

    if data.get("schema") != WIKI_SCHEMA:
        errors.append(f"schema must be {WIKI_SCHEMA}")

    page_id = data.get("id")
    match = PAGE_ID_RE.fullmatch(page_id) if isinstance(page_id, str) else None
    if match is None:
        errors.append("id must look like <course>.<type>.<slug>")
        match = None

    course = data.get("course")
    if course not in COURSE_CODES:
        errors.append("course must be one of the six course codes")
    page_type = data.get("type")
    if page_type not in PAGE_TYPES:
        errors.append("type must be one of concept, source, synthesis, report, note")
    if match is not None:
        if course in COURSE_CODES and match.group("course") != course:
            errors.append("id course does not match course")
        if page_type in PAGE_TYPES and match.group("type") != page_type:
            errors.append("id type does not match type")

    title = data.get("title")
    if not isinstance(title, str) or not title.strip():
        errors.append("title must be a non-empty string")
    elif len(title) > 300:
        errors.append("title must be at most 300 characters")

    if data.get("origin") not in ORIGINS:
        errors.append("origin must be official, external, student, ai, or mixed")
    if not isinstance(data.get("ai_generated"), bool):
        errors.append("ai_generated must be a boolean")
    if data.get("status") not in STATUSES:
        errors.append("status must be draft, approved, deprecated, or withdrawn")

    reviewed_by = data.get("reviewed_by")
    if reviewed_by is not None and not isinstance(reviewed_by, str):
        errors.append("reviewed_by must be a string or null")
    reviewed_at = data.get("reviewed_at")
    if reviewed_at is not None and parse_datetime(reviewed_at) is None:
        errors.append("reviewed_at must be an ISO timestamp or null")

    for key in ("created_at", "updated_at"):
        if data.get(key) is not None and parse_datetime(data.get(key)) is None:
            errors.append(f"{key} must be an ISO timestamp or null")

    sources = data.get("sources")
    if not isinstance(sources, list):
        errors.append("sources must be a list")
    else:
        for index, evidence in enumerate(sources):
            if not isinstance(evidence, dict):
                errors.append(f"sources[{index}] must be a mapping")
                continue
            source_id = evidence.get("source_id")
            if not isinstance(source_id, str) or not source_id.strip():
                errors.append(f"sources[{index}].source_id must be a non-empty string")
            page = evidence.get("page")
            if not isinstance(page, int) or isinstance(page, bool) or page < 1:
                errors.append(f"sources[{index}].page must be a positive integer")
            quote = evidence.get("quote")
            if not isinstance(quote, str) or not quote.strip():
                errors.append(f"sources[{index}].quote must be a non-empty string")
            if not has_valid_bbox(evidence.get("bbox")):
                errors.append(f"sources[{index}].bbox must contain four numbers")

    for key in ("concepts", "tags"):
        value = data.get(key)
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            errors.append(f"{key} must be a list of strings")

    aliases = data.get("aliases")
    if aliases is not None and (
        not isinstance(aliases, list)
        or not all(isinstance(item, str) and item.strip() for item in aliases)
    ):
        errors.append("aliases must be a list of strings")

    prerequisites = data.get("prerequisites")
    if prerequisites is not None:
        if not isinstance(prerequisites, list):
            errors.append("prerequisites must be a list of concept ids")
        elif page_type != "concept":
            errors.append("prerequisites are only allowed on concept pages")
        else:
            seen: set[str] = set()
            for index, prerequisite in enumerate(prerequisites):
                match = (
                    PAGE_ID_RE.fullmatch(prerequisite) if isinstance(prerequisite, str) else None
                )
                if match is None or match.group("type") != "concept":
                    errors.append(f"prerequisites[{index}] must be a <course>.concept.<slug> id")
                elif match.group("course") != course:
                    errors.append(f"prerequisites[{index}] must belong to the same course")
                elif prerequisite == page_id:
                    errors.append(f"prerequisites[{index}] cannot reference the page itself")
                elif prerequisite in seen:
                    errors.append(f"prerequisites[{index}] is a duplicate")
                else:
                    seen.add(prerequisite)

    return errors


def page_from_text(path: str, text: str) -> WikiPageRecord:
    data, body = split_page_text(text)
    errors = validate_frontmatter(data)
    if errors:
        raise WikiValidationError(errors)
    return WikiPageRecord(
        id=str(data["id"]),
        course=str(data["course"]),
        type=str(data["type"]),
        title=str(data["title"]),
        origin=str(data["origin"]),
        ai_generated=bool(data["ai_generated"]),
        status=str(data["status"]),
        path=path,
        body=body.strip(),
        frontmatter=data,
    )


def ensure_valid_page(page: WikiPageRecord) -> None:
    errors = validate_frontmatter(page.frontmatter)
    if errors:
        raise WikiValidationError(errors)


def apply_proposal(page: WikiPageRecord, proposal: dict[str, Any]) -> WikiPageRecord:
    """Merge reviewable content fields into a page, keeping its current status."""

    frontmatter = dict(page.frontmatter)
    title = page.title
    body = page.body
    if "title" in proposal:
        title = str(proposal["title"]).strip()
        frontmatter["title"] = title
    if "body" in proposal:
        body = str(proposal["body"]).strip()
    if "tags" in proposal:
        frontmatter["tags"] = [str(item) for item in proposal["tags"]]
    if "concepts" in proposal:
        frontmatter["concepts"] = [str(item) for item in proposal["concepts"]]
    if "sources" in proposal:
        frontmatter["sources"] = proposal["sources"]
    return replace(page, title=title, body=body, frontmatter=frontmatter)


def is_editable_page(page: WikiPageRecord) -> bool:
    if page.status != "draft":
        return False
    if page.type == "note" and page.origin == "student" and not page.ai_generated:
        return True
    drafting = page.frontmatter.get("drafting")
    return (
        page.type in EVIDENCE_TYPES
        and isinstance(drafting, dict)
        and drafting.get("status") == "failed"
    )


def source_page_origin(kind: str) -> str:
    """External references keep their origin; every other course material is official."""
    return "external" if kind == "external" else "official"


def _clean_bbox(value: object) -> list[float]:
    if not has_valid_bbox(value):
        return list(WHOLE_PAGE_BBOX)
    return [round(max(0.0, min(1.0, float(number))), 4) for number in cast(list[float], value)]


def _excerpt(text: str, *, limit: int = 400) -> str:
    normalized = normalize_text(text)
    if len(normalized) <= limit:
        return normalized
    clipped = normalized[:limit]
    trimmed = clipped.rsplit(" ", 1)[0] if " " in clipped else clipped
    return trimmed or normalized[:limit]


def extractable_pages(pages: list[SourcePage]) -> list[int]:
    """Pages that contain text and therefore can carry evidence."""

    return [
        page.page_number
        for page in sorted(pages, key=lambda item: item.page_number)
        if normalize_text(page.text) or normalize_text(page.markdown)
    ]


def source_page_evidence(source: Source, pages: list[SourcePage]) -> list[dict[str, Any]]:
    """Build one near-verbatim, position-anchored evidence record per cited page."""

    evidence: list[dict[str, Any]] = []
    for page in sorted(pages, key=lambda item: item.page_number):
        text = normalize_text(page.text) or normalize_text(page.markdown)
        if not text:
            continue
        chosen_text = text
        bbox = list(WHOLE_PAGE_BBOX)
        block_texts: list[tuple[str, dict[str, Any]]] = []
        for block in page.blocks or []:
            if not isinstance(block, dict):
                continue
            block_text = normalize_text(str(block.get("text") or block.get("markdown") or ""))
            if block_text:
                block_texts.append((block_text, block))
        if block_texts:
            # Prefer a readable paragraph over a short heading, then fall back
            # to the first block when the page only has labels.
            chosen_text, chosen_block = next(
                (item for item in block_texts if len(item[0]) >= 40),
                block_texts[0],
            )
            bbox = _clean_bbox(chosen_block.get("bbox"))
        quote = _excerpt(chosen_text)
        if not quote:
            continue
        evidence.append(
            {
                "source_id": str(source.id),
                "page": page.page_number,
                "quote": quote,
                "bbox": bbox,
            }
        )
    return evidence


def source_page_body(source: Source, pages: list[SourcePage]) -> str:
    lines = [
        f"# {source.title}",
        "",
        f"Near-verbatim extract from `{source.filename}` "
        f"(version {source.version}). No summary has been added.",
        "",
    ]
    for page in sorted(pages, key=lambda item: item.page_number):
        lines.extend([f"## Page {page.page_number}", ""])
        content = page.markdown.strip() or page.text.strip()
        lines.append(content if content else "_No text was extracted from this page._")
        lines.append("")
    return "\n".join(lines).strip()


def _same_source_page(existing: WikiPageRecord, candidate: WikiPageRecord) -> bool:
    ignored = {"created_at", "updated_at", "reviewed_at"}
    old = {key: value for key, value in existing.frontmatter.items() if key not in ignored}
    new = {key: value for key, value in candidate.frontmatter.items() if key not in ignored}
    return existing.body == candidate.body and old == new


def _evidence_records(page: WikiPageRecord) -> list[EvidenceRecord]:
    records: list[EvidenceRecord] = []
    for evidence in page.sources:
        source_id = evidence.get("source_id")
        if not isinstance(source_id, str) or not source_id:
            continue
        page_number = evidence.get("page")
        quote = evidence.get("quote")
        bbox = evidence.get("bbox")
        records.append(
            EvidenceRecord(
                source_id=source_id,
                page=page_number if isinstance(page_number, int) else None,
                quote=quote if isinstance(quote, str) else "",
                bbox=(
                    [float(value) for value in cast(list[float], bbox)]
                    if has_valid_bbox(bbox)
                    else []
                ),
            )
        )
    return records


def _page_lookup_maps(
    pages: list[WikiPageRecord],
) -> tuple[dict[str, WikiPageRecord], dict[str, WikiPageRecord]]:
    """Resolve canonical ids and paths plus every persisted move alias."""

    by_id = {page.id: page for page in pages}
    by_path = {page.path: page for page in pages}
    for page in pages:
        for alias in page.aliases:
            by_id.setdefault(alias, page)
            by_path.setdefault(alias, page)
    return by_id, by_path


def _resolve_page(pages: list[WikiPageRecord], key: str) -> WikiPageRecord | None:
    by_id, by_path = _page_lookup_maps(pages)
    return by_id.get(key) or by_path.get(key)


def _resolve_link_target(
    page: WikiPageRecord,
    link: dict[str, Any],
    by_id: dict[str, WikiPageRecord],
    by_path: dict[str, WikiPageRecord],
) -> WikiPageRecord | None:
    target = str(link["target"])
    if link["kind"] == "wiki":
        return by_id.get(target) or by_path.get(target)
    return by_path.get(resolve_markdown_target(page, target))


def page_link_map(page: WikiPageRecord, pages: list[WikiPageRecord]) -> dict[str, str]:
    """Map raw Markdown link targets to stable page ids for in-app navigation."""
    by_id, by_path = _page_lookup_maps(pages)
    links: dict[str, str] = {}
    for link in extract_links(page):
        target_page = _resolve_link_target(page, link, by_id, by_path)
        if target_page is not None:
            links[str(link["target"])] = target_page.id
    return links


def deleted_link_targets(
    page: WikiPageRecord,
    pages: list[WikiPageRecord],
    deleted_keys: set[str],
) -> list[str]:
    """Return raw link targets whose previously existing page was deleted."""

    by_id, by_path = _page_lookup_maps(pages)
    targets: list[str] = []
    for link in extract_links(page):
        target = str(link["target"])
        if _resolve_link_target(page, link, by_id, by_path) is not None:
            continue
        key = target if link["kind"] == "wiki" else resolve_markdown_target(page, target)
        if key in deleted_keys and target not in targets:
            targets.append(target)
    return targets


def incoming_page_links(
    page: WikiPageRecord,
    pages: list[WikiPageRecord],
) -> list[dict[str, Any]]:
    """Return summaries of active pages whose links resolve to ``page``."""

    by_id, by_path = _page_lookup_maps(pages)
    incoming: list[dict[str, Any]] = []
    for source_page in sorted(
        pages,
        key=lambda item: (item.course, item.title.casefold(), item.id),
    ):
        if source_page.id == page.id or source_page.status == "withdrawn":
            continue
        targets: list[str] = []
        for link in extract_links(source_page):
            target = str(link["target"])
            target_page = _resolve_link_target(source_page, link, by_id, by_path)
            if target_page is not None and target_page.id == page.id and target not in targets:
                targets.append(target)
        if targets:
            incoming.append(
                {
                    "id": source_page.id,
                    "title": source_page.title,
                    "path": source_page.path,
                    "course": source_page.course,
                    "type": source_page.type,
                    "status": source_page.status,
                    "targets": targets,
                }
            )
    return incoming


def deletable_page(pages: list[WikiPageRecord], page_id: str) -> WikiPageRecord:
    """Resolve a page for deletion, rejecting non-deletable and hidden pages."""

    page = _resolve_page(pages, page_id)
    if page is None or page.status == "withdrawn":
        raise WikiNotFound(page_id)
    if page.type not in DELETABLE_PAGE_TYPES:
        raise WikiNotDeletable(page.id, page.type)
    return page


def extract_links(page: WikiPageRecord) -> list[dict[str, Any]]:
    links: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    for match in WIKI_LINK_RE.finditer(page.body):
        target = match.group(1).strip()
        if target and ("wiki", target) not in seen:
            seen.add(("wiki", target))
            links.append({"kind": "wiki", "target": target})

    for match in MARKDOWN_LINK_RE.finditer(page.body):
        target = match.group(1).strip()
        if not target:
            continue
        if target.startswith("/wiki/"):
            wiki_target = unquote(target[len("/wiki/") :])
            if wiki_target and ("wiki", wiki_target) not in seen:
                seen.add(("wiki", wiki_target))
                links.append({"kind": "wiki", "target": wiki_target})
            continue
        if target.startswith(EXTERNAL_LINK_PREFIXES) or not target.endswith(".md"):
            continue
        if ("markdown", target) not in seen:
            seen.add(("markdown", target))
            links.append({"kind": "markdown", "target": target})
    return links


def resolve_markdown_target(page: WikiPageRecord, target: str) -> str:
    path = posixpath.normpath(posixpath.join(posixpath.dirname(page.path), target))
    return path


def _snippet(body: str, term: str, *, limit: int = 240) -> str:
    text = " ".join(body.split())
    if not term:
        return text[:limit]
    folded = text.casefold()
    positions = [
        position for token in term.split() if (position := folded.find(token.casefold())) >= 0
    ]
    start = max(0, (min(positions) if positions else 0) - 80)
    end = min(len(text), start + limit)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(text) else ""
    return f"{prefix}{text[start:end].strip()}{suffix}"


def _status_boost() -> Any:
    return case(
        (WikiPageRow.status == "approved", 0.9),
        (WikiPageRow.status == "draft", 0.2),
        else_=0.0,
    )


def _status_rank() -> Any:
    return case(
        (WikiPageRow.status == "approved", 2),
        (WikiPageRow.status == "draft", 1),
        else_=0,
    )


def _origin_boost() -> Any:
    return case(
        (WikiPageRow.origin == "official", 0.3),
        (WikiPageRow.origin == "external", 0.2),
        (WikiPageRow.origin == "mixed", 0.15),
        (WikiPageRow.origin == "student", 0.1),
        else_=0.0,
    )


def lint_result(findings: list[dict[str, Any]], moment: datetime) -> dict[str, Any]:
    findings.sort(
        key=lambda item: (
            0 if item["severity"] == "error" else 1,
            str(item["code"]),
            str(item["path"] or ""),
            str(item["details"].get("target", "")),
        )
    )
    return {
        "findings": findings,
        "counts": {
            "error": sum(1 for item in findings if item["severity"] == "error"),
            "warning": sum(1 for item in findings if item["severity"] == "warning"),
        },
        "checked_at": isoformat(moment),
    }


class WikiRepository:
    """Filesystem and Git operations for one wiki directory."""

    def __init__(self, root: Path, *, stale_draft_days: int = 30) -> None:
        self.root = root
        self.stale_draft_days = stale_draft_days

    # -- Git ---------------------------------------------------------------

    def ensure_repo(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        if (self.root / ".git").is_dir():
            return
        try:
            self._git("init", "-q", "-b", "main")
            self._git("config", "commit.gpgsign", "false")
            self._git("config", "core.autocrlf", "false")
        except FileNotFoundError as exc:
            raise WikiError(
                "wiki.git_unavailable",
                "Git is required to store the wiki.",
                status_code=500,
            ) from exc

    def _git(
        self,
        *args: str,
        env: dict[str, str] | None = None,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=self.root,
            check=check,
            capture_output=True,
            text=True,
            env=env,
        )

    def commit(self, *, actor: str, action: str, page_id: str, status: str) -> str | None:
        self.ensure_repo()
        self._git("add", "-A")
        changed = self._git("status", "--porcelain").stdout.strip()
        if not changed:
            return None
        subject = f"wiki: {action} {page_id} [{status}] by {actor}"
        message = (
            f"{subject}\n\n"
            f"Wiki-Actor: {actor}\n"
            f"Wiki-Page: {page_id}\n"
            f"Wiki-Action: {action}\n"
            f"Wiki-Status: {status}\n"
        )
        env = {
            **os.environ,
            "GIT_AUTHOR_NAME": actor,
            "GIT_AUTHOR_EMAIL": f"{slugify(actor)}@atlas.local",
            "GIT_COMMITTER_NAME": actor,
            "GIT_COMMITTER_EMAIL": f"{slugify(actor)}@atlas.local",
        }
        try:
            self._git("commit", "-q", "-m", message, env=env)
        except FileNotFoundError as exc:
            raise WikiError(
                "wiki.git_unavailable",
                "Git is required to store the wiki.",
                status_code=500,
            ) from exc
        return self._git("rev-parse", "HEAD").stdout.strip()

    def is_clean(self) -> bool:
        if not (self.root / ".git").is_dir():
            return True
        return not self._git("status", "--porcelain").stdout.strip()

    def deletion_commit(self, page: WikiPageRecord) -> str | None:
        """Return the commit that already recorded the page deletion, if any."""

        if not (self.root / ".git").is_dir():
            return None
        result = self._git(
            "log",
            "-n",
            "1",
            "--format=%H",
            "--fixed-strings",
            "--all-match",
            "--grep",
            f"Wiki-Page: {page.id}",
            "--grep",
            "Wiki-Action: delete",
            check=False,
        )
        if result.returncode != 0:
            return None
        commit = result.stdout.strip()
        return commit or None

    def deleted_page_keys(self) -> set[str]:
        """Return ids, paths, and aliases recorded by prior deletion commits."""

        if not (self.root / ".git").is_dir():
            return set()
        log = self._git(
            "log",
            "--format=%H%x1f%B%x1e",
            "--fixed-strings",
            "--grep=Wiki-Action: delete",
            check=False,
        )
        if log.returncode != 0 or not log.stdout.strip():
            return set()
        keys: set[str] = set()
        for record in log.stdout.split("\x1e"):
            record = record.strip("\n")
            if not record:
                continue
            fields = record.split("\x1f", 1)
            if len(fields) != 2:
                continue
            commit, message = fields[0].strip(), fields[1]
            if not re.search(r"^Wiki-Action: delete$", message, re.MULTILINE):
                continue
            page_match = re.search(r"^Wiki-Page: (.+)$", message, re.MULTILINE)
            if page_match:
                keys.add(page_match.group(1).strip())
            diff = self._git(
                "diff-tree",
                "--no-commit-id",
                "--name-only",
                "-r",
                "--diff-filter=D",
                commit,
                check=False,
            )
            for path in diff.stdout.splitlines():
                path = path.strip()
                if not path:
                    continue
                keys.add(path)
                previous = self._git("show", f"{commit}^:{path}", check=False)
                if previous.returncode != 0:
                    continue
                try:
                    data, _ = split_page_text(previous.stdout)
                except WikiValidationError:
                    continue
                aliases = data.get("aliases")
                if isinstance(aliases, list):
                    keys.update(
                        alias for alias in aliases if isinstance(alias, str) and alias.strip()
                    )
        return keys

    def history(self, page: WikiPageRecord) -> list[dict[str, Any]]:
        if not (self.root / ".git").is_dir():
            return []
        result = self._git(
            "log",
            "--follow",
            "--format=%H%x1f%an%x1f%aI%x1f%s%x1f%B%x1e",
            "--",
            page.path,
            check=False,
        )
        if result.returncode != 0:
            return []
        items: list[dict[str, Any]] = []
        for record in result.stdout.split("\x1e"):
            record = record.strip("\n")
            if not record:
                continue
            fields = record.split("\x1f", 4)
            if len(fields) != 5:
                continue
            commit_hash, author, created_at, subject, full_message = fields
            action_match = re.search(r"^Wiki-Action: (\S+)$", full_message, re.MULTILINE)
            status_match = re.search(r"^Wiki-Status: (\S+)$", full_message, re.MULTILINE)
            items.append(
                {
                    "commit": commit_hash,
                    "short_commit": commit_hash[:8],
                    "author": author,
                    "created_at": created_at,
                    "subject": subject,
                    "message": full_message.strip(),
                    "action": action_match.group(1) if action_match else "write",
                    "status": status_match.group(1) if status_match else None,
                }
            )
        return items

    def content_at(self, commit: str, path: str) -> str | None:
        if COMMIT_RE.fullmatch(commit) is None:
            raise WikiConflict(
                "wiki.invalid_commit",
                "The revision identifier is invalid.",
                details={"commit": commit},
            )
        result = self._git("show", f"{commit}:{path}", check=False)
        if result.returncode != 0:
            return None
        return result.stdout

    # -- Files -------------------------------------------------------------

    def page_files(self) -> list[Path]:
        if not self.root.is_dir():
            return []
        files: list[Path] = []
        for course in COURSE_CODES:
            for collection in COLLECTIONS.values():
                directory = self.root / course / collection
                if directory.is_dir():
                    files.extend(sorted(directory.glob("*.md")))
        return files

    def read_all(self) -> tuple[list[WikiPageRecord], list[InvalidPage]]:
        pages: list[WikiPageRecord] = []
        invalid: list[InvalidPage] = []
        root_resolved = self.root.resolve()
        for path in self.page_files():
            try:
                if not path.resolve().is_relative_to(root_resolved):
                    invalid.append(
                        InvalidPage(
                            path=path.relative_to(self.root).as_posix(),
                            message="page path escapes the wiki directory",
                            errors=("page path escapes the wiki directory",),
                        )
                    )
                    continue
                relative = path.relative_to(self.root).as_posix()
                page = page_from_text(relative, path.read_text(encoding="utf-8"))
                pages.append(page)
            except (OSError, WikiValidationError) as exc:
                relative = path.relative_to(self.root).as_posix()
                if isinstance(exc, WikiValidationError):
                    invalid.append(
                        InvalidPage(
                            path=relative,
                            message="; ".join(exc.errors),
                            errors=tuple(exc.errors),
                        )
                    )
                else:
                    invalid.append(InvalidPage(path=relative, message=str(exc), errors=(str(exc),)))
        return pages, invalid

    def find(self, page_id: str) -> WikiPageRecord:
        pages, _ = self.read_all()
        page = _resolve_page(pages, page_id)
        if page is None:
            raise WikiNotFound(page_id)
        return page

    def write_page(self, page: WikiPageRecord) -> None:
        path = self.root / page.path
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(path, render_page(page.frontmatter, page.body))

    def delete_page(self, page: WikiPageRecord) -> None:
        path = self.root / page.path
        if path.is_file():
            path.unlink()

    def generate_support_files(
        self,
        pages: list[WikiPageRecord],
        *,
        pending: dict[str, str] | None = None,
    ) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        active_pages = [page for page in pages if page.status != "withdrawn"]
        by_course: dict[str, list[WikiPageRecord]] = {course: [] for course in COURSE_CODES}
        for page in active_pages:
            by_course.setdefault(page.course, []).append(page)

        atomic_write(self.root / "index.md", self._root_index(by_course))
        for course in COURSE_CODES:
            directory = self.root / course
            directory.mkdir(parents=True, exist_ok=True)
            atomic_write(directory / "index.md", self._course_index(course, by_course[course]))
        atomic_write(self.root / "schema.md", self._schema_document())
        atomic_write(self.root / "write-log.md", self._write_log(pending))

    def _root_index(self, by_course: dict[str, list[WikiPageRecord]]) -> str:
        lines = [
            "# ATLAS wiki",
            "",
            "Generated by the study service from page frontmatter. Do not edit by hand.",
            "",
            "## Courses",
            "",
        ]
        for course in COURSE_CODES:
            pages = by_course.get(course, [])
            approved = sum(1 for page in pages if page.status == "approved")
            lines.append(
                f"- [{COURSE_TITLES[course]}]({course}/index.md) — "
                f"{len(pages)} page{'s' if len(pages) != 1 else ''}, {approved} approved"
            )
        lines.extend(
            [
                "",
                "## Collections",
                "",
                "- concepts — reviewed explanations and definitions",
                "- sources — near-verbatim source extracts with evidence",
                "- syntheses — cross-source explanations and tutor answers",
                "- reports — course reports and exam-critical summaries",
                "- notes — student-authored notes",
                "",
                "See [schema.md](schema.md) for the frontmatter contract and "
                "[write-log.md](write-log.md) for recent writes.",
                "",
            ]
        )
        return "\n".join(lines)

    def _course_index(self, course: str, pages: list[WikiPageRecord]) -> str:
        lines = [
            f"# {course.upper()} — {COURSE_TITLES[course]}",
            "",
            "Generated by the study service from page frontmatter. Do not edit by hand.",
            "",
        ]
        if not pages:
            lines.extend(["No pages yet.", ""])
            return "\n".join(lines)
        for page_type in PAGE_TYPES:
            collection = [page for page in pages if page.type == page_type]
            if not collection:
                continue
            lines.extend([f"## {COLLECTIONS[page_type].title()}", ""])
            for page in sorted(collection, key=lambda item: item.title.casefold()):
                relative = posixpath.relpath(page.path, course)
                provenance = f"{page.status} · {page.origin}"
                if page.ai_generated:
                    provenance += " · ai"
                lines.append(f"- [{page.title}]({relative}) — {provenance}")
            lines.append("")
        return "\n".join(lines)

    def _schema_document(self) -> str:
        return """# ATLAS wiki schema

Every page is Markdown with YAML frontmatter conforming to `atlas/wiki/v1`.
The study service owns writes; generated indexes are not pages.

```yaml
---
schema: atlas/wiki/v1
id: ada.concept.recursion
course: ada
type: concept
title: Récursion
origin: official
ai_generated: true
status: draft
reviewed_by: null
reviewed_at: null
sources:
  - source_id: ada-s04
    page: 12
    quote: "Une fonction récursive s'appelle elle-même..."
    bbox: [0.12, 0.34, 0.88, 0.56]
concepts: [ada.concept.functions]
prerequisites: [ada.concept.functions]
tags: [python, recursion]
aliases: []
created_at: 2026-12-07T10:00:00Z
updated_at: 2026-12-07T10:00:00Z
---
```

## Rules

- `id` is the stable key: `<course>.<type>.<slug>`.
- `course` is one of `ada`, `euler`, `turing`, `codd`, `shannon`, `berners`.
- `type` is one of `concept`, `source`, `synthesis`, `report`, `note`.
- `origin` is `official`, `external`, `student`, `ai`, or `mixed`.
- `ai_generated` records who wrote the text and is independent of `origin`.
- `status` is `draft`, `approved`, `deprecated`, or `withdrawn` (reserved for
  generated source pages whose source is in Trash).
- `sources` carries evidence: source, page, quote, and normalised bounding box.
- `prerequisites` is an optional list of concept ids shown on the progress
  views. Mastery is not propagated along these edges.
- `aliases` is an optional list of prior page ids and paths. Generated source
  pages use it to resolve old links and IDs after a course move.
- `created_at` and `updated_at` are optional Atlas extensions used by stale-draft
  lint; unknown keys are preserved.
- Internal links use `[[page-id]]`. Relative Markdown links to `.md` files also
  open the target page in the app.
- Approved, deprecated, and withdrawn pages are read-only in the normal editor.
  Changes to approved pages arrive through the review queue.
"""

    def _write_log(self, pending: dict[str, str] | None = None) -> str:
        lines = [
            "# Wiki write log",
            "",
            "Generated from Git history. Most recent writes first.",
            "The `pending` row is the write in the current commit; Git cannot embed",
            "the hash of the commit that contains this file.",
            "",
            "| Commit | Time | Actor | Write |",
            "|---|---|---|---|",
        ]
        if pending is not None:
            actor = pending["actor"]
            subject = (
                f"wiki: {pending['action']} {pending['page_id']} [{pending['status']}] by {actor}"
            )
            lines.append(
                f"| `pending` | {isoformat(utcnow())} | {actor} | {subject.replace('|', '/')} |"
            )

        wrote_history = False
        if (self.root / ".git").is_dir():
            result = self._git(
                "log",
                "-n",
                "50",
                "--format=%H%x1f%an%x1f%aI%x1f%s",
                check=False,
            )
            if result.returncode == 0 and result.stdout.strip():
                wrote_history = True
                for row in result.stdout.splitlines():
                    fields = row.split("\x1f")
                    if len(fields) != 4:
                        continue
                    commit_hash, author, created_at, subject = fields
                    lines.append(
                        f"| `{commit_hash[:8]}` | {created_at} | {author} | "
                        f"{subject.replace('|', '/')} |"
                    )
        if pending is None and not wrote_history:
            lines.extend(["", "No writes yet."])
        lines.append("")
        return "\n".join(lines)

    # -- Lint --------------------------------------------------------------

    def lint(self, *, now: datetime | None = None) -> dict[str, Any]:
        moment = now or utcnow()
        pages, invalid = self.read_all()
        active_pages = [page for page in pages if page.status != "withdrawn"]
        page_by_id, page_by_path = _page_lookup_maps(pages)
        findings: list[dict[str, Any]] = []

        for item in invalid:
            findings.append(
                {
                    "code": "wiki.lint.invalid_frontmatter",
                    "severity": "error",
                    "page_id": None,
                    "path": item.path,
                    "message": f"Invalid frontmatter: {item.message}",
                    "details": {"errors": list(item.errors)},
                }
            )

        incoming: set[str] = set()
        for page in active_pages:
            for link in extract_links(page):
                target = str(link["target"])
                target_id: str | None = None
                if link["kind"] == "wiki":
                    target_page = page_by_id.get(target) or page_by_path.get(target)
                    if target_page is not None:
                        target_id = target_page.id
                    else:
                        findings.append(
                            {
                                "code": "wiki.lint.broken_link",
                                "severity": "error",
                                "page_id": page.id,
                                "path": page.path,
                                "message": f"Broken wiki link: {target}",
                                "details": {"target": target, "kind": "wiki"},
                            }
                        )
                else:
                    resolved_path = resolve_markdown_target(page, target)
                    if resolved_path in page_by_path:
                        target_id = page_by_path[resolved_path].id
                    elif (self.root / resolved_path).is_file():
                        target_id = None
                    else:
                        findings.append(
                            {
                                "code": "wiki.lint.broken_link",
                                "severity": "error",
                                "page_id": page.id,
                                "path": page.path,
                                "message": f"Broken Markdown link: {target}",
                                "details": {"target": target, "kind": "markdown"},
                            }
                        )
                if target_id is not None:
                    incoming.add(target_id)

        for page in active_pages:
            if page.type in EVIDENCE_TYPES and not page.sources:
                findings.append(
                    {
                        "code": "wiki.lint.missing_evidence",
                        "severity": "error",
                        "page_id": page.id,
                        "path": page.path,
                        "message": "A reviewed knowledge page needs at least one evidence record.",
                        "details": {"type": page.type},
                    }
                )
            # Source pages are leaves reached from the Sources view, not from
            # wiki links, so they would otherwise dirty lint on every ingest.
            if page.type != "source" and page.id not in incoming:
                findings.append(
                    {
                        "code": "wiki.lint.orphan",
                        "severity": "warning",
                        "page_id": page.id,
                        "path": page.path,
                        "message": "No other wiki page links to this page.",
                        "details": {"id": page.id},
                    }
                )
            updated_at = page.updated_at
            if updated_at is None:
                try:
                    updated_at = datetime.fromtimestamp(
                        (self.root / page.path).stat().st_mtime, tz=UTC
                    )
                except OSError:
                    updated_at = None
            if (
                page.status == "draft"
                and updated_at is not None
                and updated_at < moment - timedelta(days=self.stale_draft_days)
            ):
                findings.append(
                    {
                        "code": "wiki.lint.stale_draft",
                        "severity": "warning",
                        "page_id": page.id,
                        "path": page.path,
                        "message": (
                            f"Draft has not been updated for more than "
                            f"{self.stale_draft_days} days."
                        ),
                        "details": {
                            "updated_at": isoformat(updated_at),
                            "stale_days": self.stale_draft_days,
                        },
                    }
                )

        return lint_result(findings, moment)


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(content, encoding="utf-8")
    os.replace(temporary, path)


class WikiService:
    """Application-facing wiki operations shared by the UI and later MCP tools."""

    def __init__(self, settings: Settings) -> None:
        self.repository = WikiRepository(
            settings.wiki_dir,
            stale_draft_days=settings.wiki_stale_draft_days,
        )
        self.public_base_url = settings.public_base_url
        self._lock = asyncio.Lock()

    async def sync(self, session: AsyncSession) -> None:
        async with self._lock:
            await self._sync(session)

    async def _sync(self, session: AsyncSession, *, commit: bool = True) -> None:
        pages, _ = self.repository.read_all()
        page_by_id, page_by_path = _page_lookup_maps(pages)
        existing = {row.id: row for row in await session.scalars(select(WikiPageRow))}
        for page in pages:
            row = existing.pop(page.id, None)
            if row is None:
                row = WikiPageRow(id=page.id)
                session.add(row)
            row.course = page.course
            row.type = page.type
            row.title = page.title
            row.origin = page.origin
            row.ai_generated = page.ai_generated
            row.status = page.status
            row.path = page.path
            row.content_hash = page_content_hash(page)
            row.body = page.body
            row.frontmatter = json_safe(page.frontmatter)
            row.created_at = page.created_at or utcnow()
            row.updated_at = page.updated_at or utcnow()

            await session.execute(delete(WikiLink).where(WikiLink.page_id == page.id))
            for link in extract_links(page):
                target = str(link["target"])
                target_page = _resolve_link_target(page, link, page_by_id, page_by_path)
                session.add(
                    WikiLink(
                        page_id=page.id,
                        target=target,
                        kind=str(link["kind"]),
                        resolved=target_page is not None,
                        target_page_id=target_page.id if target_page else None,
                    )
                )

            await session.execute(delete(WikiEvidence).where(WikiEvidence.page_id == page.id))
            for position, evidence in enumerate(page.sources):
                session.add(
                    WikiEvidence(
                        page_id=page.id,
                        position=position,
                        source_ref=str(evidence["source_id"]),
                        page_number=int(evidence["page"]),
                        quote=str(evidence["quote"]),
                        bbox=[float(value) for value in evidence["bbox"]],
                    )
                )

            await session.execute(delete(ConceptEdge).where(ConceptEdge.source_page_id == page.id))
            if page.type == "concept":
                for prerequisite_id in dict.fromkeys(page.prerequisites):
                    if prerequisite_id == page.id:
                        continue
                    session.add(
                        ConceptEdge(
                            course=page.course,
                            prerequisite_id=prerequisite_id,
                            source_page_id=page.id,
                        )
                    )

        for stale_id in existing:
            await session.execute(delete(WikiPageRow).where(WikiPageRow.id == stale_id))
        if commit:
            await session.commit()
        else:
            await session.flush()

    async def _persist(
        self,
        session: AsyncSession,
        page: WikiPageRecord,
        *,
        actor: str,
        action: str,
        remove_path: str | None = None,
    ) -> tuple[dict[str, Any], str | None]:
        ensure_valid_page(page)
        if remove_path is not None and remove_path != page.path:
            previous = self.repository.root / remove_path
            if previous.is_file():
                previous.unlink()
        self.repository.write_page(page)
        current, _ = self.repository.read_all()
        self.repository.generate_support_files(
            current,
            pending={
                "actor": actor,
                "action": action,
                "page_id": page.id,
                "status": page.status,
            },
        )
        report = await self._lint_report(session)
        commit = self.repository.commit(
            actor=actor,
            action=action,
            page_id=page.id,
            status=page.status,
        )
        await self._sync(session)
        return report, commit

    async def create_note(
        self,
        session: AsyncSession,
        *,
        actor: str,
        course: str,
        title: str,
        body: str,
        tags: list[str],
        concepts: list[str],
    ) -> tuple[WikiPageRecord, dict[str, Any], str | None]:
        async with self._lock:
            pages, _ = self.repository.read_all()
            slug = self._unique_slug(course, "note", title, pages)
            moment = utcnow()
            page = WikiPageRecord(
                id=page_id_for(course, "note", slug),
                course=course,
                type="note",
                title=title.strip(),
                origin="student",
                ai_generated=False,
                status="draft",
                path=page_path_for(course, "note", slug),
                body=body.strip(),
                frontmatter={
                    "schema": WIKI_SCHEMA,
                    "id": page_id_for(course, "note", slug),
                    "course": course,
                    "type": "note",
                    "title": title.strip(),
                    "origin": "student",
                    "ai_generated": False,
                    "status": "draft",
                    "reviewed_by": None,
                    "reviewed_at": None,
                    "sources": [],
                    "concepts": concepts,
                    "tags": tags,
                    "created_at": isoformat(moment),
                    "updated_at": isoformat(moment),
                },
            )
            report, commit = await self._persist(session, page, actor=actor, action="create")
            return page, report, commit

    async def create_draft_page(
        self,
        session: AsyncSession,
        *,
        actor: str,
        course: str,
        page_type: str,
        title: str,
        body: str,
        origin: str,
        ai_generated: bool,
        sources: list[dict[str, Any]] | None = None,
        concepts: list[str] | None = None,
        tags: list[str] | None = None,
        exam_critical: bool = False,
        extra_frontmatter: dict[str, Any] | None = None,
    ) -> tuple[WikiPageRecord, dict[str, Any], str | None]:
        """Create a reviewable draft for an AI-written or imported knowledge page."""

        if course not in COURSE_CODES:
            raise WikiValidationError(["course must be one of the six course codes"])
        if page_type not in ("concept", "synthesis", "report", "note"):
            raise WikiValidationError(["type must be concept, synthesis, report, or note"])
        if origin not in ORIGINS:
            raise WikiValidationError(["origin must be official, external, student, ai, or mixed"])
        if not title.strip():
            raise WikiValidationError(["title must be a non-empty string"])

        async with self._lock:
            pages, _ = self.repository.read_all()
            slug = self._unique_slug(course, page_type, title, pages)
            moment = utcnow()
            page_id = page_id_for(course, page_type, slug)
            frontmatter = {
                "schema": WIKI_SCHEMA,
                "id": page_id,
                "course": course,
                "type": page_type,
                "title": title.strip(),
                "origin": origin,
                "ai_generated": ai_generated,
                "status": "draft",
                "reviewed_by": None,
                "reviewed_at": None,
                "sources": sources or [],
                "concepts": concepts or [],
                "tags": tags or [],
                "created_at": isoformat(moment),
                "updated_at": isoformat(moment),
            }
            if exam_critical:
                frontmatter["exam_critical"] = True
            if extra_frontmatter:
                reserved = {
                    "schema",
                    "id",
                    "course",
                    "type",
                    "title",
                    "origin",
                    "ai_generated",
                    "status",
                    "reviewed_by",
                    "reviewed_at",
                    "sources",
                    "concepts",
                    "tags",
                    "created_at",
                    "updated_at",
                }
                frontmatter.update(
                    {key: value for key, value in extra_frontmatter.items() if key not in reserved}
                )
            page = WikiPageRecord(
                id=page_id,
                course=course,
                type=page_type,
                title=title.strip(),
                origin=origin,
                ai_generated=ai_generated,
                status="draft",
                path=page_path_for(course, page_type, slug),
                body=body.strip(),
                frontmatter=frontmatter,
            )
            report, commit = await self._persist(session, page, actor=actor, action="create")
            return page, report, commit

    async def upsert_source_page(
        self,
        session: AsyncSession,
        *,
        source: Source,
        pages: list[SourcePage],
        actor: str = "atlas",
    ) -> tuple[WikiPageRecord | None, dict[str, Any], str | None]:
        """Create or refresh the near-verbatim wiki page for one source document.

        The page is keyed by ``source_document_id`` so every version of the same
        document reuses one wiki page and one Git history, while evidence moves
        to the newest readable version. Sensitive sources never create a new
        published page; an existing page is refreshed in place and kept
        ``withdrawn`` until the source is course material again.
        """

        async with self._lock:
            all_pages, _ = self.repository.read_all()
            document_id = str(source.document_id)
            existing = next(
                (
                    candidate
                    for candidate in all_pages
                    if candidate.type == "source"
                    and candidate.frontmatter.get("source_document_id") == document_id
                ),
                None,
            )
            sensitive = not may_leave_machine(source.sensitivity)
            if existing is None and sensitive:
                return None, await self._lint_report(session), None
            desired_status = "withdrawn" if sensitive else "approved"
            evidence = source_page_evidence(source, pages)
            expected_pages = extractable_pages(pages)
            moment = utcnow()
            remove_path: str | None = None
            if existing is None:
                slug = self._unique_slug(source.course, "source", source.title, all_pages)
                page_id = page_id_for(source.course, "source", slug)
                path = page_path_for(source.course, "source", slug)
                frontmatter: dict[str, Any] = {}
                created_at = moment
                action = "create"
            else:
                frontmatter = dict(existing.frontmatter)
                created_at = existing.created_at or moment
                if existing.course != source.course:
                    base_slug = existing.id.split(".", 2)[2]
                    slug = self._unique_slug_from_base(
                        source.course,
                        "source",
                        base_slug,
                        all_pages,
                        exclude_id=existing.id,
                    )
                    page_id = page_id_for(source.course, "source", slug)
                    path = page_path_for(source.course, "source", slug)
                    aliases = list(existing.aliases)
                    for alias in (existing.id, existing.path):
                        if alias not in aliases:
                            aliases.append(alias)
                    aliases = [
                        alias for alias in dict.fromkeys(aliases) if alias not in (page_id, path)
                    ]
                    if aliases:
                        frontmatter["aliases"] = aliases
                    else:
                        frontmatter.pop("aliases", None)
                    remove_path = existing.path
                    action = "move"
                else:
                    page_id = existing.id
                    path = existing.path
                    action = (
                        "withdraw" if sensitive and existing.status != "withdrawn" else "update"
                    )

            source_format = format_for_media_type(source.media_type)
            frontmatter.update(
                {
                    "schema": WIKI_SCHEMA,
                    "id": page_id,
                    "course": source.course,
                    "type": "source",
                    "title": source.title,
                    "origin": source_page_origin(source.kind),
                    "ai_generated": False,
                    "status": desired_status,
                    "sensitivity": source.sensitivity,
                    "reviewed_by": "atlas",
                    "reviewed_at": isoformat(moment),
                    "sources": evidence,
                    "source_id": str(source.id),
                    "source_document_id": document_id,
                    "source_version": source.version,
                    "source_kind": source.kind,
                    "source_format": source_format,
                    "source_filename": source.filename,
                    "source_page_count": len(pages),
                    "source_pages": expected_pages,
                    "concepts": [],
                    "tags": list(dict.fromkeys(("source", source.kind, source_format))),
                    "created_at": isoformat(created_at),
                    "updated_at": isoformat(moment),
                }
            )
            candidate = WikiPageRecord(
                id=page_id,
                course=source.course,
                type="source",
                title=source.title,
                origin=source_page_origin(source.kind),
                ai_generated=False,
                status=desired_status,
                path=path,
                body=source_page_body(source, pages),
                frontmatter=frontmatter,
            )
            if existing is not None and _same_source_page(existing, candidate):
                return existing, await self._lint_report(session), None
            report, commit = await self._persist(
                session,
                candidate,
                actor=actor,
                action=action,
                remove_path=remove_path,
            )
            return candidate, report, commit

    async def _withdraw_page(
        self,
        session: AsyncSession,
        page: WikiPageRecord,
        *,
        actor: str,
    ) -> WikiPageRecord:
        frontmatter = dict(page.frontmatter)
        frontmatter["status"] = "withdrawn"
        frontmatter["updated_at"] = isoformat(utcnow())
        withdrawn = replace(page, status="withdrawn", frontmatter=frontmatter)
        await self._persist(
            session,
            withdrawn,
            actor=actor,
            action="withdraw",
        )
        return withdrawn

    async def withdraw_source_page(
        self,
        session: AsyncSession,
        source: Source,
        *,
        actor: str = "atlas",
    ) -> tuple[WikiPageRecord | None, str | None]:
        """Withdraw the generated wiki page for a source document while trashed.

        The Markdown file, page identity, evidence, and Git history stay intact;
        only the status changes so browse, search, embeddings, and backfill skip
        the page until Restore republishes it.
        """

        async with self._lock:
            all_pages, _ = self.repository.read_all()
            document_id = str(source.document_id)
            existing = next(
                (
                    candidate
                    for candidate in all_pages
                    if candidate.type == "source"
                    and candidate.frontmatter.get("source_document_id") == document_id
                ),
                None,
            )
            if existing is None or existing.status == "withdrawn":
                return existing, None
            withdrawn = await self._withdraw_page(session, existing, actor=actor)
            return withdrawn, None

    async def citing_source_pages(
        self,
        *,
        document_id: uuid.UUID,
        source_ids: list[uuid.UUID],
    ) -> list[WikiPageRecord]:
        """Return non-generated pages whose Markdown evidence cites these versions."""

        if not source_ids:
            return []
        wanted = {str(value) for value in source_ids}
        async with self._lock:
            pages, _ = self.repository.read_all()
        citing = [
            page
            for page in pages
            if not (
                page.type == "source"
                and str(page.frontmatter.get("source_document_id") or "") == str(document_id)
            )
            and any(
                isinstance(evidence, dict) and str(evidence.get("source_id") or "") in wanted
                for evidence in page.sources
            )
        ]
        return sorted(citing, key=lambda page: (page.course, page.title, page.id))

    def _delete_page_and_commit(self, page: WikiPageRecord, *, actor: str) -> str | None:
        self.repository.delete_page(page)
        remaining, _ = self.repository.read_all()
        self.repository.generate_support_files(
            remaining,
            pending={
                "actor": actor,
                "action": "delete",
                "page_id": page.id,
                "status": "deleted",
            },
        )
        commit = self.repository.commit(
            actor=actor,
            action="delete",
            page_id=page.id,
            status="deleted",
        )
        if commit is None:
            commit = self.repository.deletion_commit(page)
        return commit

    async def delete_source_page(
        self,
        session: AsyncSession,
        source: Source,
        *,
        actor: str = "atlas",
    ) -> tuple[WikiPageRecord | None, str | None]:
        """Permanently delete the generated wiki page for a purged source document.

        The Markdown file, its generated index rows, and its rebuildable database
        mirror are removed together and recorded as one Git deletion commit.
        """

        async with self._lock:
            all_pages, _ = self.repository.read_all()
            document_id = str(source.document_id)
            existing = next(
                (
                    candidate
                    for candidate in all_pages
                    if candidate.type == "source"
                    and candidate.frontmatter.get("source_document_id") == document_id
                ),
                None,
            )
            if existing is None:
                # A previous attempt may have removed the Markdown but failed
                # before the index/Git commit or the rebuildable database
                # mirror converged. Use that stale row to finish the deletion.
                stale = await session.scalar(
                    select(WikiPageRow).where(
                        WikiPageRow.type == "source",
                        WikiPageRow.frontmatter["source_document_id"].astext == document_id,
                    )
                )
                if stale is None:
                    return None, None
                existing = WikiPageRecord(
                    id=stale.id,
                    course=stale.course,
                    type=stale.type,
                    title=stale.title,
                    origin=stale.origin,
                    ai_generated=stale.ai_generated,
                    status=stale.status,
                    path=stale.path,
                    body=stale.body,
                    frontmatter=dict(stale.frontmatter or {}),
                )
                already_committed = self.repository.deletion_commit(existing)
                if already_committed is not None and self.repository.is_clean():
                    # The Git deletion and indexes already converged; only the
                    # rebuildable database mirror still needs to catch up.
                    # The caller owns the transaction so a later purge failure
                    # leaves the stale row available for retry.
                    await self._sync(session, commit=False)
                    return existing, already_committed
                commit = self._delete_page_and_commit(existing, actor=actor)
            else:
                commit = self._delete_page_and_commit(existing, actor=actor)

            # Keep the mirror update in the caller's purge transaction; the
            # Markdown and Git deletion are already durable, and rollback
            # keeps the stale row for a convergent retry.
            await self._sync(session, commit=False)
            return existing, commit

    async def withdraw_trashed_source_pages(
        self,
        session: AsyncSession,
        *,
        actor: str = "system",
    ) -> list[WikiPageRecord]:
        """Withdraw generated pages for trashed documents, including migrated ones."""

        trashed_documents = {
            str(value)
            for value in await session.scalars(
                select(Source.document_id).where(Source.trashed_at.is_not(None)).distinct()
            )
        }
        if not trashed_documents:
            return []
        withdrawn: list[WikiPageRecord] = []
        async with self._lock:
            pages, _ = self.repository.read_all()
            for page in pages:
                if page.type != "source":
                    continue
                document_id = str(page.frontmatter.get("source_document_id") or "")
                if document_id not in trashed_documents:
                    continue
                if page.status == "withdrawn":
                    withdrawn.append(page)
                    continue
                withdrawn.append(await self._withdraw_page(session, page, actor=actor))
        return withdrawn

    async def publish_source(
        self,
        session: AsyncSession,
        source_id: uuid.UUID,
        *,
        actor: str = "atlas",
    ) -> WikiPageRecord | None:
        """Publish the current version of one course source, if it is eligible."""

        source = await session.get(Source, source_id)
        if (
            source is None
            or source.trashed_at is not None
            or source.status != "ready"
            or not may_leave_machine(source.sensitivity)
        ):
            return None
        latest_version = await session.scalar(
            select(func.max(Source.version)).where(Source.document_id == source.document_id)
        )
        if latest_version is not None and source.version < latest_version:
            return None
        pages = list(
            await session.scalars(
                select(SourcePage)
                .where(SourcePage.source_id == source.id)
                .order_by(SourcePage.page_number)
            )
        )
        if not pages:
            return None
        page, _, _ = await self.upsert_source_page(
            session,
            source=source,
            pages=pages,
            actor=actor,
        )
        return page

    async def backfill_source_pages(self, session: AsyncSession) -> int:
        """Publish source pages for course sources that predate this feature."""

        source_ids = list(
            await session.scalars(
                select(Source.id)
                .where(
                    Source.status == "ready",
                    Source.trashed_at.is_(None),
                    Source.sensitivity == COURSE_SENSITIVITY,
                )
                .order_by(Source.created_at, Source.id)
            )
        )
        published = 0
        for source_id in source_ids:
            try:
                if await self.publish_source(session, source_id) is not None:
                    published += 1
            except Exception:
                await session.rollback()
                logger.exception(
                    "source page backfill failed",
                    extra={"source_id": str(source_id)},
                )
        return published

    @staticmethod
    def _patched_draft(
        page: WikiPageRecord,
        *,
        title: str | None,
        body: str | None,
        tags: list[str] | None,
        concepts: list[str] | None,
        sources: list[dict[str, Any]] | None = None,
        origin: str | None = None,
        ai_generated: bool | None = None,
        exam_critical: bool | None = None,
    ) -> WikiPageRecord:
        frontmatter = dict(page.frontmatter)
        if title is not None:
            frontmatter["title"] = title.strip()
        if tags is not None:
            frontmatter["tags"] = tags
        if concepts is not None:
            frontmatter["concepts"] = concepts
        if sources is not None:
            frontmatter["sources"] = sources
        if origin is not None:
            frontmatter["origin"] = origin
        if ai_generated is not None:
            frontmatter["ai_generated"] = ai_generated
        if exam_critical is True:
            frontmatter["exam_critical"] = True
        elif exam_critical is False:
            frontmatter.pop("exam_critical", None)
        frontmatter["updated_at"] = isoformat(utcnow())
        return replace(
            page,
            title=str(frontmatter["title"]),
            body=(body.strip() if body is not None else page.body),
            origin=str(frontmatter["origin"]),
            ai_generated=bool(frontmatter["ai_generated"]),
            frontmatter=frontmatter,
        )

    async def update_page(
        self,
        session: AsyncSession,
        *,
        actor: str,
        page_id: str,
        title: str | None,
        body: str | None,
        tags: list[str] | None,
        concepts: list[str] | None,
    ) -> tuple[WikiPageRecord, dict[str, Any], str | None]:
        async with self._lock:
            page = self.repository.find(page_id)
            if page.status != "draft":
                raise WikiPageLocked(page.id, page.status)
            if not is_editable_page(page):
                raise WikiNotEditable(page.id)

            updated = self._patched_draft(
                page,
                title=title,
                body=body,
                tags=tags,
                concepts=concepts,
            )
            report, commit = await self._persist(session, updated, actor=actor, action="update")
            return updated, report, commit

    async def update_draft_page(
        self,
        session: AsyncSession,
        *,
        actor: str,
        page_id: str,
        title: str | None = None,
        body: str | None = None,
        tags: list[str] | None = None,
        concepts: list[str] | None = None,
        sources: list[dict[str, Any]] | None = None,
        origin: str | None = None,
        ai_generated: bool | None = None,
        exam_critical: bool | None = None,
    ) -> tuple[WikiPageRecord, dict[str, Any], str | None]:
        """Update an agent-owned draft without weakening the approved-page lock."""

        async with self._lock:
            page = self.repository.find(page_id)
            if page.status != "draft":
                raise WikiPageLocked(page.id, page.status)
            if page.type == "source":
                raise WikiNotEditable(page.id)

            updated = self._patched_draft(
                page,
                title=title,
                body=body,
                tags=tags,
                concepts=concepts,
                sources=sources,
                origin=origin,
                ai_generated=ai_generated,
                exam_critical=exam_critical,
            )
            report, commit = await self._persist(session, updated, actor=actor, action="update")
            return updated, report, commit

    async def approve_from_review(
        self,
        session: AsyncSession,
        *,
        actor: str,
        page_id: str,
        proposal: dict[str, Any] | None,
        base_content_hash: str | None,
    ) -> tuple[WikiPageRecord, dict[str, Any], str | None]:
        """Approve a draft, or apply a reviewed proposal to an approved page."""

        async with self._lock:
            page = self.repository.find(page_id)
            if page.status in ("deprecated", "withdrawn"):
                raise WikiPageLocked(page.id, page.status)
            if page.status == "approved" and not proposal:
                raise WikiConflict(
                    "review.proposal_missing",
                    "A proposal is required to change an approved page.",
                    details={"page_id": page.id},
                )
            if page.status not in ("draft", "approved"):
                raise WikiPageLocked(page.id, page.status)

            current_hash = page_content_hash(page)
            if base_content_hash and base_content_hash != current_hash:
                raise WikiConflict(
                    "review.proposal_stale",
                    "The page changed after this proposal was created. Resubmit the proposal.",
                    details={
                        "page_id": page.id,
                        "expected_base": base_content_hash,
                        "current_base": current_hash,
                    },
                )

            merged = apply_proposal(page, proposal) if proposal else page
            frontmatter = dict(merged.frontmatter)
            body = merged.body
            title = merged.title

            moment = isoformat(utcnow())
            frontmatter["status"] = "approved"
            frontmatter["reviewed_by"] = actor
            frontmatter["reviewed_at"] = moment
            frontmatter["updated_at"] = moment
            approved = replace(
                page,
                title=title,
                body=body,
                status="approved",
                frontmatter=frontmatter,
            )
            ensure_valid_page(approved)
            report, commit = await self._persist(
                session,
                approved,
                actor=actor,
                action="approve",
            )
            return approved, report, commit

    async def review_page(
        self,
        session: AsyncSession,
        *,
        actor: str,
        page_id: str,
        status: Literal["approved", "deprecated"],
    ) -> tuple[WikiPageRecord, dict[str, Any], str | None]:
        async with self._lock:
            page = self.repository.find(page_id)
            if page.status == status:
                raise WikiConflict(
                    "wiki.status_unchanged",
                    f"The page is already {status}.",
                    details={"page_id": page.id, "status": status},
                )
            if page.status in ("deprecated", "withdrawn"):
                raise WikiPageLocked(page.id, page.status)
            if status == "approved" and page.status != "draft":
                raise WikiPageLocked(page.id, page.status)

            frontmatter = dict(page.frontmatter)
            frontmatter["status"] = status
            frontmatter["reviewed_by"] = actor
            frontmatter["reviewed_at"] = isoformat(utcnow())
            frontmatter["updated_at"] = isoformat(utcnow())
            reviewed = replace(page, status=status, frontmatter=frontmatter)
            report, commit = await self._persist(
                session,
                reviewed,
                actor=actor,
                action="approve" if status == "approved" else "deprecate",
            )
            return reviewed, report, commit

    async def revert_page(
        self,
        session: AsyncSession,
        *,
        actor: str,
        page_id: str,
        commit: str,
    ) -> tuple[WikiPageRecord, dict[str, Any], str | None]:
        async with self._lock:
            page = self.repository.find(page_id)
            if page.status != "draft":
                raise WikiPageLocked(page.id, page.status)
            if not is_editable_page(page):
                raise WikiNotEditable(page.id)
            content = self.repository.content_at(commit, page.path)
            if content is None:
                raise WikiConflict(
                    "wiki.revision_not_found",
                    "That revision does not contain this page.",
                    details={"page_id": page.id, "commit": commit},
                )
            restored = page_from_text(page.path, content)
            if restored.id != page.id:
                raise WikiConflict(
                    "wiki.revision_mismatch",
                    "That revision belongs to a different page.",
                    details={"page_id": page.id, "commit": commit},
                )
            frontmatter = dict(restored.frontmatter)
            frontmatter["status"] = page.status
            frontmatter["reviewed_by"] = page.reviewed_by
            frontmatter["reviewed_at"] = isoformat(page.reviewed_at)
            frontmatter["updated_at"] = isoformat(utcnow())
            reverted = replace(
                page,
                title=restored.title,
                origin=restored.origin,
                ai_generated=restored.ai_generated,
                body=restored.body,
                frontmatter=frontmatter,
            )
            report, new_commit = await self._persist(
                session, reverted, actor=actor, action="revert"
            )
            return reverted, report, new_commit

    def _active_page(
        self,
        pages: list[WikiPageRecord],
        page_id: str,
    ) -> WikiPageRecord:
        page = _resolve_page(pages, page_id)
        if page is None or page.status == "withdrawn":
            raise WikiNotFound(page_id)
        return page

    async def get_page(self, page_id: str) -> tuple[WikiPageRecord, dict[str, str]]:
        async with self._lock:
            pages, _ = self.repository.read_all()
            page = self._active_page(pages, page_id)
            return page, page_link_map(page, pages)

    async def get_page_detail(
        self,
        page_id: str,
    ) -> tuple[WikiPageRecord, dict[str, str], list[str]]:
        async with self._lock:
            pages, _ = self.repository.read_all()
            page = self._active_page(pages, page_id)
            links = page_link_map(page, pages)
            by_id, by_path = _page_lookup_maps(pages)
            links_list = extract_links(page)
            has_unresolved = any(
                _resolve_link_target(page, link, by_id, by_path) is None for link in links_list
            )
            deleted = (
                deleted_link_targets(page, pages, self.repository.deleted_page_keys())
                if has_unresolved
                else []
            )
            return page, links, deleted

    def _review_target_ids(self, page: WikiPageRecord) -> list[str]:
        return list(dict.fromkeys([page.id, page.path, *page.aliases]))

    async def _pending_page_reviews(
        self,
        session: AsyncSession,
        page: WikiPageRecord,
    ) -> list[ReviewItem]:
        rows = await session.scalars(
            select(ReviewItem)
            .where(
                ReviewItem.kind == "wiki_page",
                ReviewItem.target_id.in_(self._review_target_ids(page)),
                ReviewItem.status == "pending",
            )
            .order_by(ReviewItem.created_at, ReviewItem.id)
        )
        return list(rows)

    @staticmethod
    def _pending_review_summary(row: ReviewItem) -> dict[str, Any]:
        return {
            "id": str(row.id),
            "kind": row.kind,
            "target_id": row.target_id,
            "course": row.course,
            "tier": row.tier,
            "status": row.status,
            "title": row.title,
            "requester": row.requester,
            "assignee": row.assignee,
            "reason": row.reason,
            "created_at": isoformat(row.created_at),
        }

    async def delete_impact(
        self,
        session: AsyncSession,
        page_id: str,
    ) -> dict[str, Any]:
        """Describe incoming links and pending reviews before page deletion."""

        async with self._lock:
            pages, _ = self.repository.read_all()
            page = deletable_page(pages, page_id)
            incoming = incoming_page_links(page, pages)
            pending = await self._pending_page_reviews(session, page)
            return {
                "page": page_summary(page),
                "incoming_links": incoming,
                "pending_reviews": [self._pending_review_summary(row) for row in pending],
            }

    async def delete_page(
        self,
        session: AsyncSession,
        *,
        actor: str,
        page_id: str,
    ) -> dict[str, Any]:
        """Delete an eligible page's Markdown, index rows, and pending reviews."""

        async with self._lock:
            pages, _ = self.repository.read_all()
            page = deletable_page(pages, page_id)
            incoming = incoming_page_links(page, pages)
            pending = await self._pending_page_reviews(session, page)

            commit = self._delete_page_and_commit(page, actor=actor)

            now = utcnow()
            withdrawn_ids: list[str] = []
            for row in pending:
                row.status = "withdrawn"
                row.decision = None
                row.decided_by = actor
                row.decided_at = now
                row.updated_at = now
                withdrawn_ids.append(str(row.id))

            await session.execute(
                delete(WikiPageEmbedding).where(WikiPageEmbedding.page_id == page.id)
            )
            await session.execute(delete(WikiLink).where(WikiLink.page_id == page.id))
            await session.execute(delete(WikiEvidence).where(WikiEvidence.page_id == page.id))
            await session.execute(delete(ConceptEdge).where(ConceptEdge.source_page_id == page.id))
            # Re-sync the remaining pages so links to the deleted page become
            # unresolved and the stale database mirror row is removed.
            await self._sync(session, commit=False)

            session.add(
                AuditLog(
                    actor=actor,
                    action="wiki.page.delete",
                    target_type="wiki_page",
                    target_id=page.id,
                    details=json_safe(
                        {
                            "page_id": page.id,
                            "course": page.course,
                            "type": page.type,
                            "title": page.title,
                            "path": page.path,
                            "previous_status": page.status,
                            "commit": commit,
                            "aliases": page.aliases,
                            "incoming_links": [
                                {
                                    "id": item["id"],
                                    "title": item["title"],
                                    "targets": item["targets"],
                                }
                                for item in incoming
                            ],
                            "withdrawn_review_ids": withdrawn_ids,
                        }
                    ),
                )
            )
            await session.commit()

            deleted_summary = page_summary(page)
            deleted_summary.pop("status")
            return {
                "page": deleted_summary,
                "commit": commit,
                "withdrawn_review_ids": withdrawn_ids,
            }

    async def history(self, page_id: str) -> list[dict[str, Any]]:
        async with self._lock:
            page = self.repository.find(page_id)
            return self.repository.history(page)

    async def evidence(self, session: AsyncSession, page_id: str) -> dict[str, Any]:
        page, _ = await self.get_page(page_id)
        resolver = EvidenceResolver(session, public_base_url=self.public_base_url)
        resolved = await resolver.resolve_many(_evidence_records(page))
        cited_pages = {item.page for item in resolved if item.page is not None}
        expected_pages = expected_evidence_pages(page.frontmatter)
        uncited_pages = [number for number in expected_pages if number not in cited_pages]
        return {
            "page_id": page.id,
            "items": [item.as_dict() for item in resolved],
            "summary": {
                "total": len(resolved),
                "resolved": sum(1 for item in resolved if item.resolved),
                "broken": sum(1 for item in resolved if not item.resolved),
                "missing_evidence": not resolved,
                "requires_evidence": page.type in EVIDENCE_TYPES,
                "uncited_pages": uncited_pages,
            },
            "checked_at": isoformat(utcnow()),
        }

    async def lint(self, session: AsyncSession) -> dict[str, Any]:
        async with self._lock:
            return await self._lint_report(session)

    async def _lint_report(self, session: AsyncSession) -> dict[str, Any]:
        report = self.repository.lint()
        pages, _ = self.repository.read_all()
        findings = list(report["findings"])
        await self._append_evidence_findings(session, pages, findings)
        return lint_result(findings, utcnow())

    async def _append_evidence_findings(
        self,
        session: AsyncSession,
        pages: list[WikiPageRecord],
        findings: list[dict[str, Any]],
    ) -> None:
        resolver = EvidenceResolver(session, public_base_url=self.public_base_url)
        for page in pages:
            if page.status == "withdrawn":
                continue
            records = _evidence_records(page)
            if records:
                resolved = await resolver.resolve_many(records)
                for position, item in enumerate(resolved):
                    if not item.issues:
                        continue
                    findings.append(
                        {
                            "code": "wiki.lint.broken_evidence",
                            "severity": "error",
                            "page_id": page.id,
                            "path": page.path,
                            "message": "An evidence record does not fully resolve to its source.",
                            "details": {
                                "position": position,
                                "source_id": item.source_id,
                                "page": item.page,
                                "issues": [issue["code"] for issue in item.issues],
                            },
                        }
                    )
            if page.type != "source":
                continue
            expected_pages = expected_evidence_pages(page.frontmatter)
            if not expected_pages:
                continue
            cited_pages = {
                int(evidence["page"])
                for evidence in page.sources
                if isinstance(evidence.get("page"), int)
                and not isinstance(evidence.get("page"), bool)
            }
            missing_pages = [number for number in expected_pages if number not in cited_pages]
            if missing_pages:
                findings.append(
                    {
                        "code": "wiki.lint.uncited_evidence",
                        "severity": "error",
                        "page_id": page.id,
                        "path": page.path,
                        "message": "A source page has extracted pages without evidence.",
                        "details": {"pages": missing_pages},
                    }
                )

    async def list_pages(
        self,
        session: AsyncSession,
        *,
        q: str = "",
        course: str | None = None,
        page_type: str | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        term = q.strip()
        score_label: Any = None
        statement = select(WikiPageRow).where(WikiPageRow.status != "withdrawn")
        if term:
            french_query = func.websearch_to_tsquery("french", term)
            english_query = func.websearch_to_tsquery("english", term)
            french_match = WikiPageRow.tsv_french.op("@@")(french_query)
            english_match = WikiPageRow.tsv_english.op("@@")(english_query)
            title_match = WikiPageRow.title.ilike(f"%{term}%")
            body_match = WikiPageRow.body.ilike(f"%{term}%")
            lexical = func.greatest(
                func.ts_rank_cd(WikiPageRow.tsv_french, french_query),
                func.ts_rank_cd(WikiPageRow.tsv_english, english_query),
            )
            title_boost = case((title_match, 0.4), else_=0.0)
            body_boost = case((body_match, 0.1), else_=0.0)
            score_label = (
                lexical + title_boost + body_boost + _status_boost() + _origin_boost()
            ).label("score")
            statement = select(WikiPageRow, score_label).where(
                WikiPageRow.status != "withdrawn",
                or_(french_match, english_match, title_match, body_match),
            )
            statement = statement.order_by(
                _status_rank().desc(),
                score_label.desc(),
                WikiPageRow.updated_at.desc(),
                WikiPageRow.id,
            )
        else:
            statement = statement.order_by(
                _status_rank().desc(), WikiPageRow.updated_at.desc(), WikiPageRow.id
            )

        if course is not None:
            statement = statement.where(WikiPageRow.course == course)
        if page_type is not None:
            statement = statement.where(WikiPageRow.type == page_type)
        if status is not None:
            statement = statement.where(WikiPageRow.status == status)
        statement = statement.limit(limit)

        rows = (await session.execute(statement)).all()
        items: list[dict[str, Any]] = []
        for row in rows:
            page = cast(Any, row)[0]
            score = float(cast(Any, row)[1]) if score_label is not None else 0.0
            items.append(page_summary(page, snippet=_snippet(page.body, term), score=score))
        return items

    def _unique_slug(
        self,
        course: str,
        page_type: str,
        title: str,
        pages: list[WikiPageRecord],
    ) -> str:
        return self._unique_slug_from_base(
            course,
            page_type,
            slugify(title),
            pages,
        )

    def _unique_slug_from_base(
        self,
        course: str,
        page_type: str,
        base: str,
        pages: list[WikiPageRecord],
        *,
        exclude_id: str | None = None,
    ) -> str:
        used_ids: set[str] = set()
        used_paths: set[str] = set()
        for page in pages:
            if page.id == exclude_id:
                continue
            used_ids.add(page.id)
            used_paths.add(page.path)
            for alias in page.aliases:
                used_ids.add(alias)
                used_paths.add(alias)
        candidate = base
        suffix = 2
        while (
            page_id_for(course, page_type, candidate) in used_ids
            or page_path_for(course, page_type, candidate) in used_paths
        ):
            candidate = f"{base}-{suffix}"
            suffix += 1
        return candidate


def page_summary(
    page: WikiPageRecord | WikiPageRow,
    *,
    snippet: str = "",
    score: float = 0.0,
) -> dict[str, Any]:
    return {
        "id": page.id,
        "course": page.course,
        "type": page.type,
        "title": page.title,
        "origin": page.origin,
        "ai_generated": page.ai_generated,
        "status": page.status,
        "path": page.path,
        "snippet": snippet,
        "score": score,
    }


def page_dict(
    page: WikiPageRecord,
    *,
    links: dict[str, str] | None = None,
) -> dict[str, Any]:
    return {
        **page_summary(page, snippet=_snippet(page.body, "")),
        "body": page.body,
        "editable": is_editable_page(page),
        "links": links or {},
        "frontmatter": json_safe(page.frontmatter),
        "reviewed_by": page.reviewed_by,
        "reviewed_at": isoformat(page.reviewed_at),
        "sources": page.sources,
        "concepts": page.concepts,
        "prerequisites": page.prerequisites,
        "tags": page.tags,
        "aliases": page.aliases,
        "created_at": isoformat(page.created_at),
        "updated_at": isoformat(page.updated_at),
    }
