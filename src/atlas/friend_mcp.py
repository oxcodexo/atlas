"""Public read-only friend MCP endpoint at exact ``/mcp``.

The friend surface is deliberately separate from the internal per-scope MCP
endpoint. It authenticates a friend API key (and, in later tickets, an OAuth
access token bound to one), derives a read-only projection from that
credential, and never mutates internal tool definitions or owner data.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, cast
from urllib.parse import unquote

from mcp import MCPError, types
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import Headers
from starlette.types import Receive, Scope, Send

from atlas.chunking import WHOLE_PAGE_BBOX
from atlas.config import Settings
from atlas.evidence import citation_anchor
from atlas.formats import SourceFormat
from atlas.friend_guidance import FRIEND_INSTRUCTIONS, FRIEND_USAGE_PROMPT
from atlas.friend_keys import FRIEND_KEY_PREFIX, resolve_friend_key
from atlas.mcp import (
    MCPAuthError,
    MCPToolError,
    MCPTools,
    PageSummary,
    SourceGetPageOutput,
    SourcePageDetail,
    SourceSearchItem,
    SourceSearchOutput,
    SourceSummary,
    WikiCourseIndex,
    WikiGetOutput,
    WikiIndexCourse,
    WikiIndexOutput,
    WikiRootIndex,
    WikiSearchItem,
    WikiSearchOutput,
    _audit_target,
    _audit_write,
    _citation_targets,
    _error_code_for_status,
    _error_result,
    _send_error,
    _source_search_item,
    _success_result,
    _validate,
    _wiki_search_item,
)
from atlas.models import Chunk, Source, SourcePage
from atlas.models import WikiPage as WikiPageRow
from atlas.oauth import ACCESS_TOKEN_PREFIX, resolve_access_token
from atlas.retrieval import (
    Candidate,
    Diagnostic,
    choose_snippet,
    fts_chunk_statement,
    fts_wiki_statement,
    plain_snippet,
    ranked_payloads,
    source_signals,
    vector_chunk_statement,
    vector_wiki_statement,
    wiki_evidence,
    wiki_signals,
)
from atlas.scopes import COURSE_CODES, Course, SourceKind
from atlas.search import reciprocal_rank_fusion
from atlas.sensitivity import (
    COURSE_SENSITIVITY,
    audit_blocked,
    frontmatter_sensitivity,
    is_sensitive,
    may_leave_machine,
)
from atlas.serialization import page_dict as source_page_dict
from atlas.serialization import source_summary
from atlas.visibility import (
    filter_visible_pages,
    page_frontmatter_visible,
    page_visible,
    sensitive_evidence_pages,
    sensitive_source_ids,
    visible_wiki_clause,
)
from atlas.wiki import (
    COURSE_TITLES,
    EXTERNAL_LINK_PREFIXES,
    MARKDOWN_LINK_RE,
    PAGE_TYPES,
    WIKI_LINK_RE,
    WikiError,
    WikiNotFound,
    WikiService,
    page_dict,
    page_summary,
)

logger = logging.getLogger("atlas.friend_mcp")

# Anything shaped like a credential this service issues.
_SECRET_PATTERN = re.compile(r"atlas_[a-z]{2}_[A-Za-z0-9_-]+")
# How much of a refused request is read to name the tool it asked for.
_MAX_PEEK_BYTES = 64 * 1024
# Rejected credentials recorded per address in each window.
_AUTH_AUDIT_LIMIT = 10
_AUTH_AUDIT_WINDOW_SECONDS = 300


def _safe_name(value: str) -> str:
    """A caller-chosen name, fit for the audit log."""
    return _SECRET_PATTERN.sub("[redacted]", value)[:100]


async def _requested_tool(receive: Receive) -> str | None:
    """The tool a ``tools/call`` request names, if it is one."""
    body = bytearray()
    more = True
    while more and len(body) <= _MAX_PEEK_BYTES:
        message = await receive()
        body += message.get("body", b"")
        more = message.get("more_body", False)
    try:
        payload = json.loads(body)
        if payload["method"] != "tools/call":
            return None
        name = payload["params"]["name"]
    except (ValueError, KeyError, TypeError, RecursionError):
        return None
    return name if isinstance(name, str) else None


FRIEND_PAGE_TYPES = ("concept", "source", "synthesis", "report")
FriendPageType = Literal["concept", "source", "synthesis", "report"]


@dataclass(frozen=True)
class FriendPrincipal:
    """Authenticated friend credential and its course-scoped projection."""

    key_id: str
    label: str
    courses: tuple[str, ...]
    auth_type: str = "api_key"
    oauth_client: str | None = None

    @property
    def actor(self) -> str:
        return f"friend:{self.label}"[:64]


class _FriendInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = None


class FriendWikiIndexInput(_FriendInput):
    course: Course | None = Field(
        default=None,
        description="Return the page index for one granted course.",
    )


class FriendWikiSearchInput(_FriendInput):
    query: str = Field(
        min_length=1,
        max_length=200,
        description="Full-text and semantic search terms.",
    )
    course: Course | None = Field(
        default=None,
        description="Restrict results to one granted course.",
    )
    type: FriendPageType | None = Field(
        default=None,
        description="Restrict results to one approved page type.",
    )
    limit: int = Field(default=20, ge=1, le=50)


class FriendWikiGetInput(_FriendInput):
    page_id: str = Field(
        min_length=1,
        max_length=200,
        description="Wiki page id or path from a granted course.",
    )


class FriendSourceSearchInput(_FriendInput):
    query: str = Field(
        min_length=1,
        max_length=200,
        description="Full-text and semantic search terms.",
    )
    course: Course | None = Field(
        default=None,
        description="Restrict results to one granted course.",
    )
    kind: SourceKind | None = Field(
        default=None,
        description="Restrict results to one source kind.",
    )
    format: SourceFormat | None = Field(
        default=None,
        description="Restrict results to one source file format.",
    )
    limit: int = Field(default=20, ge=1, le=50)


class FriendSourceGetPageInput(_FriendInput):
    source_id: str = Field(
        min_length=1,
        max_length=64,
        description="Source id from a granted course.",
    )
    page: int = Field(ge=1, description="One-based source page number.")


def _tool_annotations(title: str) -> types.ToolAnnotations:
    return types.ToolAnnotations(
        title=title,
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    )


FRIEND_TOOL_DEFINITIONS: list[types.Tool] = [
    types.Tool(
        name="wiki_index",
        title="Browse granted course knowledge",
        description=(
            "Read the ATLAS wiki index for the caller's granted courses: a root "
            "list of granted course titles and approved page counts, plus an "
            "optional per-course index of approved concept, source, synthesis, "
            "and report pages. Drafts, notes, deprecated and withdrawn pages, "
            "and local-only material are excluded."
        ),
        input_schema=FriendWikiIndexInput.model_json_schema(),
        output_schema=WikiIndexOutput.model_json_schema(),
        annotations=_tool_annotations("Browse granted course knowledge"),
    ),
    types.Tool(
        name="wiki_search",
        title="Search approved wiki pages",
        description=(
            "Search approved concept, source, synthesis, and report wiki pages "
            "in the caller's granted courses using full-text and semantic "
            "retrieval. Returns ranked page metadata, snippets, public citation "
            "URLs, and visible evidence. Drafts, notes, deprecated and withdrawn "
            "pages, and local-only material are excluded."
        ),
        input_schema=FriendWikiSearchInput.model_json_schema(),
        output_schema=WikiSearchOutput.model_json_schema(),
        annotations=_tool_annotations("Search approved wiki pages"),
    ),
    types.Tool(
        name="wiki_get",
        title="Read an approved wiki page",
        description=(
            "Read one approved concept, source, synthesis, or report wiki page "
            "from the caller's granted courses, including its body, filtered "
            "link map, frontmatter, provenance, and visible evidence with public "
            "citation URLs. Hidden, local-only, or out-of-scope pages return "
            "mcp.not_found."
        ),
        input_schema=FriendWikiGetInput.model_json_schema(),
        output_schema=WikiGetOutput.model_json_schema(),
        annotations=_tool_annotations("Read an approved wiki page"),
    ),
    types.Tool(
        name="source_search",
        title="Search course sources",
        description=(
            "Search course-sensitivity source chunks in the caller's granted "
            "courses using full-text and semantic retrieval. Returns ranked "
            "chunks, source metadata, public citation URLs, and bounding boxes. "
            "Trashed, personal, and restricted sources are excluded."
        ),
        input_schema=FriendSourceSearchInput.model_json_schema(),
        output_schema=SourceSearchOutput.model_json_schema(),
        annotations=_tool_annotations("Search course sources"),
    ),
    types.Tool(
        name="source_get_page",
        title="Read a course source page",
        description=(
            "Read one page of a non-trashed course-sensitivity source in the "
            "caller's granted courses, including its markdown, blocks, "
            "bounding boxes, chunks, and public citation URL. Hidden, trashed, "
            "or out-of-scope pages return mcp.not_found."
        ),
        input_schema=FriendSourceGetPageInput.model_json_schema(),
        output_schema=SourceGetPageOutput.model_json_schema(),
        annotations=_tool_annotations("Read a course source page"),
    ),
]


def _filter_source_references(value: Any, visible_source_ids: set[str]) -> Any:
    """Drop source and citation references outside the friend projection."""

    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            if key in ("citations", "sources") and isinstance(item, list):
                cleaned[key] = [
                    _filter_source_references(reference, visible_source_ids)
                    for reference in item
                    if not (
                        isinstance(reference, dict)
                        and "source_id" in reference
                        and str(reference.get("source_id") or "") not in visible_source_ids
                    )
                ]
            elif key == "source_id" and isinstance(item, str) and item not in visible_source_ids:
                continue
            else:
                cleaned[key] = _filter_source_references(item, visible_source_ids)
        return cleaned
    if isinstance(value, list):
        return [_filter_source_references(item, visible_source_ids) for item in value]
    return value


def _link_target_visible(
    raw_target: str,
    *,
    links: Mapping[str, str],
    visible_page_ids: set[str],
    visible_source_ids: set[str],
) -> bool:
    """Whether one Markdown link target stays inside the friend projection."""

    target = raw_target.strip()
    if not target:
        return False
    if target.startswith("/wiki/"):
        wiki_target = unquote(target[len("/wiki/") :])
        candidates = [wiki_target]
        base = wiki_target.split("#", 1)[0].split("?", 1)[0]
        if base != wiki_target:
            candidates.append(base)
        for candidate in candidates:
            page_id = links.get(candidate)
            if page_id is not None:
                return page_id in visible_page_ids
        return False
    if target.startswith("/sources/"):
        rest = unquote(target[len("/sources/") :])
        source_id = rest.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
        return source_id in visible_source_ids
    if target.startswith(EXTERNAL_LINK_PREFIXES):
        return True
    base = target.split("#", 1)[0].split("?", 1)[0]
    if target in links or base in links:
        target_id = links.get(target) or links.get(base)
        return target_id in visible_page_ids
    return not base.casefold().endswith(".md")


def _sanitize_wiki_body(
    body: str,
    *,
    links: Mapping[str, str],
    visible_page_ids: set[str],
    visible_source_ids: set[str],
) -> str:
    """Strip body links whose targets are outside the friend projection.

    Internal wiki links to hidden, deleted, or unresolved pages are removed
    entirely, including any alias/label that could carry a hidden title. Links
    to visible pages and external URLs are preserved verbatim.
    """

    def wiki_link(match: re.Match[str]) -> str:
        target = match.group(1).strip()
        if links.get(target) in visible_page_ids:
            return match.group(0)
        return ""

    def markdown_link(match: re.Match[str]) -> str:
        if _link_target_visible(
            match.group(1),
            links=links,
            visible_page_ids=visible_page_ids,
            visible_source_ids=visible_source_ids,
        ):
            return match.group(0)
        return ""

    without_wiki = WIKI_LINK_RE.sub(wiki_link, body)
    return MARKDOWN_LINK_RE.sub(markdown_link, without_wiki)


class FriendMCPTools:
    """Friend read-only tool implementations bound to one running service."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self._internal = MCPTools(app)

    @property
    def settings(self) -> Settings:
        return cast(Settings, self.app.state.settings)

    async def call(
        self,
        name: str,
        arguments: dict[str, Any] | None,
        *,
        principal: FriendPrincipal,
    ) -> BaseModel:
        models: dict[str, type[BaseModel]] = {
            "wiki_index": FriendWikiIndexInput,
            "wiki_search": FriendWikiSearchInput,
            "wiki_get": FriendWikiGetInput,
            "source_search": FriendSourceSearchInput,
            "source_get_page": FriendSourceGetPageInput,
        }
        model = models.get(name)
        if model is None:
            raise MCPToolError(
                "mcp.unsupported_tool",
                "The requested MCP tool is not supported.",
                details={"tool": name},
            )
        try:
            parsed = _validate(model, arguments)
            if name == "wiki_index":
                return await self._wiki_index(principal, parsed)
            if name == "wiki_search":
                return await self._wiki_search(principal, parsed)
            if name == "wiki_get":
                return await self._wiki_get(principal, parsed)
            if name == "source_search":
                return await self._source_search(principal, parsed)
            return await self._source_get_page(principal, parsed)
        except MCPToolError:
            raise
        except WikiNotFound as exc:
            raise MCPToolError(
                "mcp.not_found",
                "The requested wiki page was not found.",
                details=exc.details,
            ) from exc
        except WikiError as exc:
            raise MCPToolError(
                _error_code_for_status(exc.status_code),
                exc.message,
                details=exc.details,
            ) from exc
        except Exception as exc:
            logger.exception("friend MCP tool failed", extra={"tool": name})
            raise MCPToolError(
                "mcp.internal_error",
                "The MCP tool failed.",
            ) from exc

    @staticmethod
    def _require_granted_course(principal: FriendPrincipal, course: Course | None) -> None:
        if course is not None and course not in principal.courses:
            raise MCPToolError(
                "mcp.forbidden_scope",
                "The requested course is outside this credential's scope.",
                details={"course": course},
            )

    @staticmethod
    def _page_not_found(page_id: str) -> MCPToolError:
        return MCPToolError(
            "mcp.not_found",
            "The requested wiki page was not found.",
            details={"page_id": page_id},
        )

    @staticmethod
    def _source_page_not_found(source_id: str, page: int) -> MCPToolError:
        return MCPToolError(
            "mcp.not_found",
            "The requested source page was not found.",
            details={"source_id": source_id, "page": page},
        )

    async def _query_vector(
        self, session: AsyncSession, term: str
    ) -> tuple[list[float] | None, str, Diagnostic | None]:
        return await self._internal._query_vector(session, term)

    async def _visible_source_ids(
        self, session: AsyncSession, principal: FriendPrincipal
    ) -> set[str]:
        """Sources in the friend projection: granted, course-sensitivity, not trashed."""

        granted = set(principal.courses)
        rows = (
            await session.execute(
                select(Source.id, Source.course, Source.sensitivity, Source.trashed_at)
            )
        ).all()
        return {
            str(source_id)
            for source_id, course, sensitivity, trashed_at in rows
            if course in granted and sensitivity == COURSE_SENSITIVITY and trashed_at is None
        }

    async def _friend_visible_page_ids(
        self,
        session: AsyncSession,
        principal: FriendPrincipal,
        *,
        sensitive_ids: set[str] | None = None,
        sensitive_pages: set[str] | None = None,
    ) -> set[str]:
        if sensitive_ids is None:
            sensitive_ids = await sensitive_source_ids(session)
        if sensitive_pages is None:
            sensitive_pages = await sensitive_evidence_pages(session, sensitive_ids)
        rows = list(
            await session.scalars(
                select(WikiPageRow).where(
                    WikiPageRow.course.in_(principal.courses),
                    WikiPageRow.status == "approved",
                    WikiPageRow.type.in_(FRIEND_PAGE_TYPES),
                )
            )
        )
        return {
            page.id
            for page in rows
            if page_visible(
                page,
                sensitive_ids=sensitive_ids,
                sensitive_pages=sensitive_pages,
            )
        }

    async def _sensitivity_blocked(
        self,
        session: AsyncSession,
        principal: FriendPrincipal,
        *,
        target_type: str,
        target_id: str,
        sensitivity: str,
        message: str,
        **extra: Any,
    ) -> MCPToolError:
        try:
            await audit_blocked(
                session,
                actor=principal.actor,
                boundary="mcp",
                target_type=target_type,
                target_id=target_id,
                sensitivity=sensitivity,
                **extra,
            )
        except Exception:
            logger.exception(
                "friend MCP sensitivity audit failed",
                extra={"key_id": principal.key_id, "target_type": target_type},
            )
        return MCPToolError(
            "mcp.sensitivity_blocked",
            message,
            details={"boundary": "mcp", "sensitivity": sensitivity, **extra},
        )

    async def _wiki_index(
        self, principal: FriendPrincipal, arguments: FriendWikiIndexInput
    ) -> WikiIndexOutput:
        self._require_granted_course(principal, arguments.course)
        granted = set(principal.courses)
        async with self.app.state.db.session() as session:
            rows = list(
                await session.scalars(
                    select(WikiPageRow)
                    .where(
                        WikiPageRow.course.in_(principal.courses),
                        WikiPageRow.status == "approved",
                        WikiPageRow.type.in_(FRIEND_PAGE_TYPES),
                    )
                    .order_by(
                        WikiPageRow.course,
                        WikiPageRow.type,
                        WikiPageRow.title,
                    )
                )
            )
            visible = await filter_visible_pages(session, rows)

        by_course: dict[str, list[WikiPageRow]] = {course: [] for course in COURSE_CODES}
        for page in visible:
            by_course.setdefault(page.course, []).append(page)

        root_courses = [
            WikiIndexCourse(
                course=course,
                title=COURSE_TITLES[course],
                page_count=len(by_course[course]),
                approved_count=sum(1 for page in by_course[course] if page.status == "approved"),
            )
            for course in COURSE_CODES
            if course in granted
        ]
        course_index: WikiCourseIndex | None = None
        if arguments.course is not None:
            pages = sorted(
                by_course[arguments.course],
                key=lambda page: (
                    PAGE_TYPES.index(page.type) if page.type in PAGE_TYPES else len(PAGE_TYPES),
                    page.title.casefold(),
                    page.id,
                ),
            )
            course_index = WikiCourseIndex(
                course=arguments.course,
                title=COURSE_TITLES[arguments.course],
                page_count=len(pages),
                approved_count=sum(1 for page in pages if page.status == "approved"),
                pages=[
                    PageSummary.model_validate(page_summary(page, snippet="", score=0.0))
                    for page in pages
                ],
            )
        return WikiIndexOutput(
            root=WikiRootIndex(title="ATLAS wiki", courses=root_courses),
            course=course_index,
        )

    async def _wiki_search(
        self, principal: FriendPrincipal, arguments: FriendWikiSearchInput
    ) -> WikiSearchOutput:
        term = arguments.query.strip()
        if not term:
            raise MCPToolError(
                "mcp.validation_error",
                "The query must not be blank.",
                details={"errors": [{"loc": ["query"], "msg": "must not be blank"}]},
            )
        self._require_granted_course(principal, arguments.course)
        settings = self.settings
        granted = principal.courses
        async with self.app.state.db.session() as session:
            query_vector, model, degraded = await self._query_vector(session, term)
            sensitive_ids = await sensitive_source_ids(session)
            sensitive_pages = await sensitive_evidence_pages(session, sensitive_ids)
            visible_source_ids = await self._visible_source_ids(session, principal)
            candidate_limit = max(settings.hybrid_candidate_limit, arguments.limit)

            def _with_wiki_filters(statement: Any) -> Any:
                statement = statement.where(
                    WikiPageRow.course.in_(granted),
                    WikiPageRow.status == "approved",
                    WikiPageRow.type.in_(FRIEND_PAGE_TYPES),
                    visible_wiki_clause(),
                )
                if arguments.course is not None:
                    statement = statement.where(WikiPageRow.course == arguments.course)
                if arguments.type is not None:
                    statement = statement.where(WikiPageRow.type == arguments.type)
                return statement

            fts_statement = _with_wiki_filters(
                fts_wiki_statement(
                    term,
                    course=arguments.course,
                    limit=candidate_limit,
                )
            )
            fts_rows = (await session.execute(fts_statement)).all()

            vector_rows: list[Any] = []
            if query_vector is not None:
                try:
                    vector_statement = _with_wiki_filters(
                        vector_wiki_statement(
                            query_vector,
                            model=model,
                            max_distance=settings.hybrid_max_cosine_distance,
                            course=arguments.course,
                            limit=candidate_limit,
                        )
                    )
                    vector_rows = list((await session.execute(vector_statement)).all())
                except Exception:
                    logger.exception("friend MCP wiki vector search failed")
                    await session.rollback()
                    vector_rows = []
                    degraded = Diagnostic(
                        "embedding.index_unavailable",
                        "Semantic search could not read its index.",
                    )

            candidates: dict[str, Candidate] = {}
            fts_keys: list[str] = []
            vector_keys: list[str] = []

            for row in fts_rows:
                page = cast(WikiPageRow, row[0])
                if (
                    page.course not in granted
                    or page.status != "approved"
                    or page.type not in FRIEND_PAGE_TYPES
                    or page.id in sensitive_pages
                    or not page_frontmatter_visible(page, sensitive_ids)
                ):
                    continue
                key = f"wiki:{page.id}"
                if key not in candidates:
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
                    candidates[key] = Candidate(
                        key=key,
                        result_type="wiki",
                        payload=_wiki_search_item(
                            page,
                            snippet=snippet,
                            evidence=[
                                item
                                for item in await wiki_evidence(session, page.id, settings)
                                if str(item.get("source_id") or "") in visible_source_ids
                            ],
                            settings=settings,
                        ),
                        signals=wiki_signals(page),
                    )
                candidates[key].matched_by.add("fulltext")
                fts_keys.append(key)

            for row in vector_rows:
                page = cast(WikiPageRow, row[0])
                if (
                    page.course not in granted
                    or page.status != "approved"
                    or page.type not in FRIEND_PAGE_TYPES
                    or page.id in sensitive_pages
                    or not page_frontmatter_visible(page, sensitive_ids)
                ):
                    continue
                key = f"wiki:{page.id}"
                if key not in candidates:
                    candidates[key] = Candidate(
                        key=key,
                        result_type="wiki",
                        payload=_wiki_search_item(
                            page,
                            snippet=plain_snippet(f"{page.title}\n\n{page.body}", term),
                            evidence=[
                                item
                                for item in await wiki_evidence(session, page.id, settings)
                                if str(item.get("source_id") or "") in visible_source_ids
                            ],
                            settings=settings,
                        ),
                        signals=wiki_signals(page),
                    )
                candidates[key].matched_by.add("vector")
                vector_keys.append(key)

            fused = reciprocal_rank_fusion(
                [fts_keys, vector_keys],
                k=settings.hybrid_rrf_k,
            )
            now = datetime.now(UTC)
            items = [
                WikiSearchItem.model_validate(payload)
                for payload in ranked_payloads(candidates, fused, now=now, limit=arguments.limit)
            ]
            return WikiSearchOutput(
                query=term,
                degraded=degraded is not None,
                degraded_reason=degraded.code if degraded is not None else None,
                embedding_model=model,
                items=items,
            )

    async def _wiki_get(
        self, principal: FriendPrincipal, arguments: FriendWikiGetInput
    ) -> WikiGetOutput:
        wiki: WikiService = self.app.state.wiki
        page, links = await wiki.get_page(arguments.page_id)
        if page.course not in principal.courses:
            raise self._page_not_found(arguments.page_id)
        declared_sensitivity = frontmatter_sensitivity(page.frontmatter)
        async with self.app.state.db.session() as session:
            if is_sensitive(declared_sensitivity):
                raise await self._sensitivity_blocked(
                    session,
                    principal,
                    target_type="wiki_page",
                    target_id=page.id,
                    sensitivity=declared_sensitivity,
                    message=(
                        "The requested wiki page is local-only and cannot be read through MCP."
                    ),
                    page_id=page.id,
                )
            if page.status != "approved" or page.type not in FRIEND_PAGE_TYPES:
                raise self._page_not_found(arguments.page_id)
            sensitive_ids = await sensitive_source_ids(session)
            sensitive_pages = await sensitive_evidence_pages(session, sensitive_ids)
            if page.id in sensitive_pages or not page_frontmatter_visible(page, sensitive_ids):
                raise self._page_not_found(arguments.page_id)
            visible_source_ids = await self._visible_source_ids(session, principal)
            visible_ids = await self._friend_visible_page_ids(
                session,
                principal,
                sensitive_ids=sensitive_ids,
                sensitive_pages=sensitive_pages,
            )
            filtered_links = {
                target: target_id for target, target_id in links.items() if target_id in visible_ids
            }
            evidence = await wiki.evidence(session, page.id)
            public_base = self.settings.public_base_url
            items = []
            for item in evidence["items"]:
                if str(item.get("source_id") or "") not in visible_source_ids:
                    continue
                citation_anchor_value = item.get("citation_anchor")
                if isinstance(citation_anchor_value, str) and citation_anchor_value.startswith("/"):
                    item["citation_url"] = f"{public_base}{citation_anchor_value}"
                items.append(item)
            summary = {
                **evidence["summary"],
                "total": len(items),
                "resolved": sum(1 for item in items if item.get("resolved")),
                "broken": sum(1 for item in items if not item.get("resolved")),
                "missing_evidence": not items,
            }
            detail = _filter_source_references(
                page_dict(page, links=filtered_links),
                visible_source_ids,
            )
            sanitized_body = _sanitize_wiki_body(
                page.body,
                links=links,
                visible_page_ids=visible_ids,
                visible_source_ids=visible_source_ids,
            )
            detail["body"] = sanitized_body
            detail["snippet"] = " ".join(sanitized_body.split())[:240]
            detail.update(
                {
                    "citation_anchor": f"/wiki/{page.id}",
                    "citation_url": f"{public_base}/wiki/{page.id}",
                    "evidence": {
                        "page_id": page.id,
                        "items": items,
                        "summary": summary,
                        "checked_at": evidence["checked_at"],
                    },
                }
            )
            return WikiGetOutput.model_validate(detail)

    async def _source_search(
        self, principal: FriendPrincipal, arguments: FriendSourceSearchInput
    ) -> SourceSearchOutput:
        term = arguments.query.strip()
        if not term:
            raise MCPToolError(
                "mcp.validation_error",
                "The query must not be blank.",
                details={"errors": [{"loc": ["query"], "msg": "must not be blank"}]},
            )
        self._require_granted_course(principal, arguments.course)
        settings = self.settings
        granted = principal.courses
        async with self.app.state.db.session() as session:
            query_vector, model, degraded = await self._query_vector(session, term)
            candidate_limit = max(settings.hybrid_candidate_limit, arguments.limit)

            def _with_source_filters(statement: Any) -> Any:
                statement = statement.where(Source.course.in_(granted))
                if arguments.course is not None:
                    statement = statement.where(Source.course == arguments.course)
                return statement

            fts_statement = _with_source_filters(
                fts_chunk_statement(
                    term,
                    course=arguments.course,
                    kind=arguments.kind,
                    format_filter=arguments.format,
                    limit=candidate_limit,
                )
            )
            fts_rows = (await session.execute(fts_statement)).all()

            vector_rows: list[Any] = []
            if query_vector is not None:
                try:
                    vector_statement = _with_source_filters(
                        vector_chunk_statement(
                            query_vector,
                            model=model,
                            max_distance=settings.hybrid_max_cosine_distance,
                            course=arguments.course,
                            kind=arguments.kind,
                            format_filter=arguments.format,
                            limit=candidate_limit,
                        )
                    )
                    vector_rows = list((await session.execute(vector_statement)).all())
                except Exception:
                    logger.exception("friend MCP source vector search failed")
                    await session.rollback()
                    vector_rows = []
                    degraded = Diagnostic(
                        "embedding.index_unavailable",
                        "Semantic search could not read its index.",
                    )

            candidates: dict[str, Candidate] = {}
            fts_keys: list[str] = []
            vector_keys: list[str] = []

            for row in fts_rows:
                chunk = cast(Chunk, row[0])
                source = cast(Source, row[1])
                if (
                    source.course not in granted
                    or source.sensitivity != COURSE_SENSITIVITY
                    or source.trashed_at is not None
                    or source.status != "ready"
                ):
                    continue
                key = f"chunk:{chunk.id}"
                if key not in candidates:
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
                    candidates[key] = Candidate(
                        key=key,
                        result_type="source",
                        payload=_source_search_item(
                            chunk, source, snippet=snippet, settings=settings
                        ),
                        signals=source_signals(source),
                    )
                candidates[key].matched_by.add("fulltext")
                fts_keys.append(key)

            for row in vector_rows:
                chunk = cast(Chunk, row[0])
                source = cast(Source, row[1])
                if (
                    source.course not in granted
                    or source.sensitivity != COURSE_SENSITIVITY
                    or source.trashed_at is not None
                    or source.status != "ready"
                ):
                    continue
                key = f"chunk:{chunk.id}"
                if key not in candidates:
                    candidates[key] = Candidate(
                        key=key,
                        result_type="source",
                        payload=_source_search_item(
                            chunk,
                            source,
                            snippet=plain_snippet(chunk.text, term),
                            settings=settings,
                        ),
                        signals=source_signals(source),
                    )
                candidates[key].matched_by.add("vector")
                vector_keys.append(key)

            fused = reciprocal_rank_fusion(
                [fts_keys, vector_keys],
                k=settings.hybrid_rrf_k,
            )
            now = datetime.now(UTC)
            items = [
                SourceSearchItem.model_validate(payload)
                for payload in ranked_payloads(candidates, fused, now=now, limit=arguments.limit)
            ]
            return SourceSearchOutput(
                query=term,
                degraded=degraded is not None,
                degraded_reason=degraded.code if degraded is not None else None,
                embedding_model=model,
                items=items,
            )

    async def _source_get_page(
        self, principal: FriendPrincipal, arguments: FriendSourceGetPageInput
    ) -> SourceGetPageOutput:
        try:
            source_id = uuid.UUID(arguments.source_id)
        except ValueError as exc:
            raise MCPToolError(
                "mcp.validation_error",
                "source_id must be a UUID.",
                details={"errors": [{"loc": ["source_id"], "msg": "must be a UUID"}]},
            ) from exc
        async with self.app.state.db.session() as session:
            source = await session.get(Source, source_id)
            if (
                source is None
                or source.trashed_at is not None
                or source.course not in principal.courses
            ):
                raise self._source_page_not_found(arguments.source_id, arguments.page)
            if not may_leave_machine(source.sensitivity):
                raise await self._sensitivity_blocked(
                    session,
                    principal,
                    target_type="source",
                    target_id=str(source.id),
                    sensitivity=source.sensitivity,
                    message=("The requested source is local-only and cannot be read through MCP."),
                    source_id=str(source.id),
                    page=arguments.page,
                )
            page = await session.scalar(
                select(SourcePage).where(
                    SourcePage.source_id == source.id,
                    SourcePage.page_number == arguments.page,
                )
            )
            if page is None:
                raise self._source_page_not_found(arguments.source_id, arguments.page)
            chunks = list(
                await session.scalars(
                    select(Chunk).where(Chunk.source_page_id == page.id).order_by(Chunk.chunk_index)
                )
            )
            bbox = (
                [float(value) for value in chunks[0].bbox]
                if chunks and chunks[0].bbox
                else list(WHOLE_PAGE_BBOX)
            )
            anchor = citation_anchor(str(source.id), page.page_number, bbox)
            detail = source_page_dict(page)
            detail["chunks"] = [
                {
                    "chunk_index": chunk.chunk_index,
                    "text": chunk.text,
                    "bbox": [float(value) for value in chunk.bbox],
                }
                for chunk in chunks
            ]
            return SourceGetPageOutput(
                source=SourceSummary.model_validate(source_summary(source)),
                page=SourcePageDetail.model_validate(detail),
                citation_anchor=anchor,
                citation_url=f"{self.settings.public_base_url}{anchor}",
            )


USAGE_PROMPT_DEFINITION = types.Prompt(
    name="atlas_usage",
    title="How to use ATLAS",
    description="Guidance for reading and citing the shared ATLAS course material.",
)


class FriendMCPEndpoint:
    """ASGI endpoint for the public read-only friend MCP surface."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self.tools = FriendMCPTools(app)
        self.server: Server[Any] = Server(
            "atlas",
            version=cast(Settings, app.state.settings).version,
            instructions=FRIEND_INSTRUCTIONS,
            on_list_tools=self._list_tools,
            on_call_tool=self._call_tool,
            on_list_prompts=self._list_prompts,
            on_get_prompt=self._get_prompt,
        )
        self.manager = StreamableHTTPSessionManager(
            app=self.server,
            json_response=True,
            stateless=True,
        )

    @property
    def settings(self) -> Settings:
        return cast(Settings, self.app.state.settings)

    @property
    def challenge_header(self) -> str:
        return (
            'Bearer resource_metadata="'
            f"{self.settings.mcp_origin}/.well-known/oauth-protected-resource/mcp"
            '"'
        )

    async def _list_prompts(
        self,
        context: ServerRequestContext[Any],
        params: types.PaginatedRequestParams | None,
    ) -> types.ListPromptsResult:
        return types.ListPromptsResult(prompts=[USAGE_PROMPT_DEFINITION])

    async def _get_prompt(
        self,
        context: ServerRequestContext[Any],
        params: types.GetPromptRequestParams,
    ) -> types.GetPromptResult:
        if params.name != USAGE_PROMPT_DEFINITION.name:
            raise MCPError(types.INVALID_PARAMS, "Unknown prompt.")
        return types.GetPromptResult(
            description=USAGE_PROMPT_DEFINITION.description,
            messages=[
                types.PromptMessage(
                    role="user",
                    content=types.TextContent(type="text", text=FRIEND_USAGE_PROMPT),
                )
            ],
        )

    async def _list_tools(
        self,
        context: ServerRequestContext[Any],
        params: types.PaginatedRequestParams | None,
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=FRIEND_TOOL_DEFINITIONS)

    def _request_principal(self, context: ServerRequestContext[Any]) -> FriendPrincipal | None:
        request = context.request
        raw_scope = getattr(request, "scope", None)
        if not isinstance(raw_scope, dict):
            return None
        value = raw_scope.get("atlas_friend_principal")
        return value if isinstance(value, FriendPrincipal) else None

    async def _audit_tool_call(
        self,
        principal: FriendPrincipal,
        params: types.CallToolRequestParams,
        *,
        status: str,
        error_code: str | None = None,
        error_details: dict[str, Any] | None = None,
        output: BaseModel | None = None,
    ) -> None:
        """Record metadata-only friend tool activity without credentials or text."""

        arguments = params.arguments if isinstance(params.arguments, dict) else {}
        details: dict[str, Any] = {
            "key_id": principal.key_id,
            "key_label": principal.label,
            "auth_type": principal.auth_type,
            "tool": _safe_name(params.name),
            "status": status,
            **_audit_target(arguments),
        }
        course = arguments.get("course")
        if isinstance(course, str) and course in COURSE_CODES:
            details["course"] = course
        if principal.oauth_client is not None:
            details["oauth_client"] = principal.oauth_client
        if error_code is not None:
            details["error_code"] = error_code
        if error_details:
            for key in ("boundary", "sensitivity"):
                value = error_details.get(key)
                if isinstance(value, str):
                    details[key] = value
        if output is not None and params.name in {"source_search", "wiki_search", "wiki_get"}:
            citations = _citation_targets(output)
            if citations:
                details["citations"] = citations
        try:
            async with self.app.state.db.session() as session:
                await _audit_write(
                    session,
                    actor=principal.actor,
                    action="mcp.tool_call",
                    target_type="mcp_tool",
                    target_id=_safe_name(params.name),
                    details=details,
                )
        except Exception:
            # Auditing is best-effort and must never change a tool outcome.
            logger.exception(
                "friend MCP tool call audit failed",
                extra={"tool": _safe_name(params.name), "key_id": principal.key_id},
            )

    async def _call_tool(
        self,
        context: ServerRequestContext[Any],
        params: types.CallToolRequestParams,
    ) -> types.CallToolResult:
        principal = self._request_principal(context)
        if principal is None:
            return _error_result(
                MCPToolError("mcp.unauthorized", "A friend credential is required.")
            )
        try:
            output = await self.tools.call(
                params.name,
                params.arguments,
                principal=principal,
            )
        except MCPToolError as exc:
            await self._audit_tool_call(
                principal,
                params,
                status="error",
                error_code=exc.code,
                error_details=exc.details,
            )
            return _error_result(exc)
        except Exception:
            logger.exception(
                "unexpected friend MCP tool failure", extra={"tool": _safe_name(params.name)}
            )
            await self._audit_tool_call(
                principal,
                params,
                status="error",
                error_code="mcp.internal_error",
            )
            return _error_result(MCPToolError("mcp.internal_error", "The MCP tool failed."))
        await self._audit_tool_call(principal, params, status="ok", output=output)
        return _success_result(output)

    async def _authenticate(self, authorization: str | None) -> FriendPrincipal:
        if authorization is None:
            raise MCPAuthError(
                "mcp.unauthorized",
                "A bearer token is required.",
                status_code=401,
            )
        scheme, separator, token = authorization.partition(" ")
        if separator == "" or scheme.lower() != "bearer" or not token.strip():
            raise MCPAuthError(
                "mcp.unauthorized",
                "A bearer token is required.",
                status_code=401,
            )
        secret = token.strip()
        try:
            async with self.app.state.db.session() as session:
                if secret.startswith(ACCESS_TOKEN_PREFIX):
                    connection = await resolve_access_token(
                        session, secret, resource=f"{self.settings.mcp_origin}/mcp"
                    )
                    if connection is not None:
                        return FriendPrincipal(
                            key_id=connection.key_id,
                            label=connection.label,
                            courses=connection.courses,
                            auth_type="oauth",
                            oauth_client=connection.client_id,
                        )
                    row = None
                else:
                    row = await resolve_friend_key(session, secret)
        except Exception as exc:
            logger.exception("friend credential lookup failed")
            raise MCPAuthError(
                "mcp.internal_error",
                "The MCP credential could not be checked.",
                status_code=500,
            ) from exc
        if row is None:
            raise MCPAuthError(
                "mcp.unauthorized",
                "The bearer token is not valid.",
                status_code=401,
            )
        return FriendPrincipal(
            key_id=str(row.id),
            label=row.label,
            courses=tuple(row.course_scopes or ()),
            auth_type="api_key",
        )

    async def _audit_refusal(
        self, *, actor: str, action: str, target_id: str, details: dict[str, Any]
    ) -> None:
        """Best-effort record of a request refused before reaching a tool."""
        try:
            async with self.app.state.db.session() as session:
                await _audit_write(
                    session,
                    actor=actor,
                    action=action,
                    target_type="mcp_tool" if action == "mcp.tool_call" else "mcp",
                    target_id=target_id,
                    details=details,
                )
        except Exception:
            logger.exception("friend MCP refusal audit failed", extra={"action": action})

    async def _audit_auth_failure(self, scope: Scope, authorization: str) -> None:
        client = scope.get("client")
        address = client[0] if client else "unknown"
        if self.app.state.oauth_limiter.retry_after(
            f"auth-audit:{address}",
            limit=_AUTH_AUDIT_LIMIT,
            window_seconds=_AUTH_AUDIT_WINDOW_SECONDS,
        ):
            return
        token = authorization.partition(" ")[2].strip()
        if token.startswith(ACCESS_TOKEN_PREFIX):
            credential = "oauth"
        elif token.startswith(FRIEND_KEY_PREFIX):
            credential = "api_key"
        else:
            credential = "unknown"
        await self._audit_refusal(
            actor="anonymous",
            action="mcp.auth_failed",
            target_id="mcp",
            details={
                "credential": credential,
                "error_code": "mcp.unauthorized",
                "address": address,
            },
        )

    async def _audit_rate_limit(self, principal: FriendPrincipal, receive: Receive) -> None:
        tool = await _requested_tool(receive)
        details: dict[str, Any] = {
            "key_id": principal.key_id,
            "key_label": principal.label,
            "auth_type": principal.auth_type,
            "status": "error",
            "error_code": "mcp.rate_limited",
        }
        if principal.oauth_client is not None:
            details["oauth_client"] = principal.oauth_client
        if tool is not None:
            details["tool"] = _safe_name(tool)
        await self._audit_refusal(
            actor=principal.actor,
            action="mcp.tool_call" if tool is not None else "mcp.rate_limited",
            target_id=_safe_name(tool) if tool is not None else "mcp",
            details=details,
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return
        headers = Headers(scope=scope)
        try:
            principal = await self._authenticate(headers.get("authorization"))
        except MCPAuthError as exc:
            # No header at all is how OAuth discovery starts, not a failure.
            authorization = headers.get("authorization")
            if exc.status_code == 401 and authorization is not None:
                await self._audit_auth_failure(scope, authorization)
            await _send_error(
                scope,
                receive,
                send,
                status_code=exc.status_code,
                code=exc.code,
                message=exc.message,
                headers={"WWW-Authenticate": self.challenge_header}
                if exc.status_code == 401
                else None,
            )
            return
        wait = self.app.state.friend_rate_limiter.retry_after(
            principal.key_id, per_minute=self.settings.friend_rate_limit_per_minute
        )
        if wait:
            await self._audit_rate_limit(principal, receive)
            await _send_error(
                scope,
                receive,
                send,
                status_code=429,
                code="mcp.rate_limited",
                message="Too many requests for this key. Try again shortly.",
                headers={"Retry-After": str(wait)},
            )
            return
        scope["atlas_friend_principal"] = principal
        await self.manager.handle_request(scope, receive, send)
