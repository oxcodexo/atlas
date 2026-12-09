"""Read-only Streamable HTTP MCP surface with per-scope bearer tokens.

The MCP boundary is deliberately separate from the browser API: it never uses
the session cookie or CSRF token, it derives the caller's scope from a hashed
bearer token, and it filters ``personal`` and ``restricted`` source material
before anything reaches an agent.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any, Literal, cast

from mcp import types
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import Text, and_, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from atlas.chunking import WHOLE_PAGE_BBOX
from atlas.config import Settings
from atlas.embeddings import EmbeddingError, EmbeddingService
from atlas.evidence import citation_anchor
from atlas.formats import SourceFormat
from atlas.language import UserLanguage, ui_language_or_default
from atlas.mcp_tokens import resolve_token_scope
from atlas.models import (
    Chunk,
    Source,
    SourcePage,
    User,
    WikiEvidence,
)
from atlas.models import (
    WikiPage as WikiPageRow,
)
from atlas.retrieval import (
    _Candidate,
    _choose_snippet,
    _Diagnostic,
    _fts_chunk_statement,
    _fts_wiki_statement,
    _plain_snippet,
    _source_payload,
    _source_signals,
    _vector_chunk_statement,
    _vector_wiki_statement,
    _wiki_evidence,
    _wiki_signals,
)
from atlas.scopes import COURSE_CODES, MCP_SCOPES, Course, SourceKind
from atlas.serialization import page_dict as source_page_dict
from atlas.serialization import source_summary
from atlas.wiki import (
    COURSE_TITLES,
    PAGE_TYPES,
    WikiError,
    WikiNotFound,
    WikiPageRecord,
    WikiService,
    lint_result,
    page_dict,
    page_summary,
)

logger = logging.getLogger("atlas.mcp")

SENSITIVE = ("personal", "restricted")
READ_ONLY_ANNOTATIONS = types.ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

PageType = Literal["concept", "source", "synthesis", "report", "note"]
PageStatus = Literal["draft", "approved", "deprecated"]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Output(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WikiIndexInput(_Input):
    course: Course | None = Field(
        default=None,
        description="Include a course index in addition to the root index.",
    )


class PageSummary(_Output):
    id: str
    course: str
    type: str
    title: str
    origin: str
    ai_generated: bool
    status: str
    path: str
    snippet: str = ""
    score: float = 0.0


class WikiIndexCourse(_Output):
    course: str
    title: str
    page_count: int
    approved_count: int


class WikiRootIndex(_Output):
    title: str
    courses: list[WikiIndexCourse]


class WikiCourseIndex(_Output):
    course: str
    title: str
    page_count: int
    approved_count: int
    pages: list[PageSummary]


class WikiIndexOutput(_Output):
    root: WikiRootIndex
    course: WikiCourseIndex | None = None


class WikiSearchInput(_Input):
    query: str = Field(min_length=1, max_length=200)
    course: Course | None = None
    type: PageType | None = None
    status: PageStatus | None = None
    limit: int = Field(default=20, ge=1, le=50)


class WikiSearchItem(PageSummary):
    citation_anchor: str
    citation_url: str
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    rrf_score: float = 0.0
    boost: float = 0.0
    matched_by: list[str] = Field(default_factory=list)


class WikiSearchOutput(_Output):
    query: str
    degraded: bool
    degraded_reason: str | None = None
    embedding_model: str
    items: list[WikiSearchItem]


class WikiGetInput(_Input):
    page_id: str = Field(min_length=1, max_length=200)


class WikiEvidenceOutput(_Output):
    page_id: str
    items: list[dict[str, Any]]
    summary: dict[str, Any]
    checked_at: str


class WikiGetOutput(_Output):
    id: str
    course: str
    type: str
    title: str
    origin: str
    ai_generated: bool
    status: str
    path: str
    snippet: str
    score: float = 0.0
    body: str
    editable: bool
    links: dict[str, str]
    frontmatter: dict[str, Any]
    reviewed_by: str | None = None
    reviewed_at: str | None = None
    sources: list[dict[str, Any]]
    concepts: list[str]
    tags: list[str]
    created_at: str | None = None
    updated_at: str | None = None
    citation_anchor: str
    citation_url: str
    evidence: WikiEvidenceOutput


class WikiLintInput(_Input):
    course: Course | None = None


class LintFinding(_Output):
    code: str
    severity: str
    page_id: str | None = None
    path: str | None = None
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class LintCounts(_Output):
    error: int
    warning: int


class WikiLintOutput(_Output):
    findings: list[LintFinding]
    counts: LintCounts
    checked_at: str


class SourceSearchInput(_Input):
    query: str = Field(min_length=1, max_length=200)
    course: Course | None = None
    kind: SourceKind | None = None
    format: SourceFormat | None = None
    limit: int = Field(default=20, ge=1, le=50)


class SourceSummary(_Output):
    id: str
    course: str
    kind: str
    sensitivity: str
    title: str
    filename: str
    media_type: str
    format: str
    version: int
    page_count: int | None = None
    status: str


class SourceSearchItem(_Output):
    chunk_id: str
    chunk_index: int
    text: str
    snippet: str
    page: int
    bbox: list[float]
    citation_anchor: str
    citation_url: str
    source_id: str
    course: str
    kind: str
    format: str
    status: str
    source: SourceSummary
    score: float
    rrf_score: float
    boost: float
    matched_by: list[str]


class SourceSearchOutput(_Output):
    query: str
    degraded: bool
    degraded_reason: str | None = None
    embedding_model: str
    items: list[SourceSearchItem]


class SourceGetPageInput(_Input):
    source_id: str = Field(min_length=1, max_length=64)
    page: int = Field(ge=1)


class SourceChunk(_Output):
    chunk_index: int
    text: str
    bbox: list[float]


class SourcePageDetail(_Output):
    id: str
    page_number: int
    engine: str
    markdown: str
    text: str
    quality_score: float
    quality_status: str
    language: str | None = None
    width: float | None = None
    height: float | None = None
    blocks: list[dict[str, Any]]
    created_at: str | None = None
    updated_at: str | None = None
    chunks: list[SourceChunk]


class SourceGetPageOutput(_Output):
    source: SourceSummary
    page: SourcePageDetail
    citation_anchor: str
    citation_url: str


class UserProfileInput(_Input):
    pass


class UserProfileOutput(_Output):
    language: UserLanguage


class MCPErrorDetail(_Output):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class MCPErrorOutput(_Output):
    error: MCPErrorDetail


class MCPToolError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


class MCPAuthError(Exception):
    def __init__(self, code: str, message: str, *, status_code: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


TOOL_DEFINITIONS = [
    types.Tool(
        name="wiki_index",
        title="Browse the wiki index",
        description="Read the root wiki index and, optionally, one course index.",
        input_schema=WikiIndexInput.model_json_schema(),
        output_schema=WikiIndexOutput.model_json_schema(),
        annotations=READ_ONLY_ANNOTATIONS,
    ),
    types.Tool(
        name="wiki_search",
        title="Search wiki pages",
        description=(
            "Search approved and draft wiki pages with full-text and semantic "
            "retrieval. Personal and restricted material is excluded."
        ),
        input_schema=WikiSearchInput.model_json_schema(),
        output_schema=WikiSearchOutput.model_json_schema(),
        annotations=READ_ONLY_ANNOTATIONS,
    ),
    types.Tool(
        name="wiki_get",
        title="Read a wiki page",
        description="Read one wiki page with provenance and resolved evidence.",
        input_schema=WikiGetInput.model_json_schema(),
        output_schema=WikiGetOutput.model_json_schema(),
        annotations=READ_ONLY_ANNOTATIONS,
    ),
    types.Tool(
        name="source_search",
        title="Search source chunks",
        description=(
            "Search course source chunks with full-text and semantic retrieval. "
            "Personal and restricted sources are excluded."
        ),
        input_schema=SourceSearchInput.model_json_schema(),
        output_schema=SourceSearchOutput.model_json_schema(),
        annotations=READ_ONLY_ANNOTATIONS,
    ),
    types.Tool(
        name="source_get_page",
        title="Read a source page",
        description=(
            "Read one course source page, its blocks, bounding boxes, and chunks. "
            "Personal and restricted sources are not readable."
        ),
        input_schema=SourceGetPageInput.model_json_schema(),
        output_schema=SourceGetPageOutput.model_json_schema(),
        annotations=READ_ONLY_ANNOTATIONS,
    ),
    types.Tool(
        name="wiki_lint",
        title="Lint the wiki",
        description="Report broken links, missing evidence, and orphaned wiki pages.",
        input_schema=WikiLintInput.model_json_schema(),
        output_schema=WikiLintOutput.model_json_schema(),
        annotations=READ_ONLY_ANNOTATIONS,
    ),
    types.Tool(
        name="user_profile",
        title="Read the account UI language",
        description=(
            "Return only the local account UI language for agent fallback. No "
            "credentials, tokens, or other account data are exposed."
        ),
        input_schema=UserProfileInput.model_json_schema(),
        output_schema=UserProfileOutput.model_json_schema(),
        annotations=READ_ONLY_ANNOTATIONS,
    ),
]
TOOLS_BY_NAME = {tool.name: tool for tool in TOOL_DEFINITIONS}


def _validate(model: type[BaseModel], arguments: dict[str, Any] | None) -> Any:
    try:
        return model.model_validate(arguments or {})
    except ValidationError as exc:
        details = {
            "errors": [
                {
                    "loc": list(error["loc"]),
                    "msg": error["msg"],
                    "type": error["type"],
                }
                for error in exc.errors()
            ]
        }
        raise MCPToolError(
            "mcp.validation_error",
            "The tool arguments are invalid.",
            details=details,
        ) from exc


def _error_result(error: MCPToolError) -> types.CallToolResult:
    payload = MCPErrorOutput(
        error=MCPErrorDetail(
            code=error.code,
            message=error.message,
            details=error.details,
        )
    ).model_dump(mode="json")
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
        structured_content=payload,
        is_error=True,
    )


def _success_result(output: BaseModel) -> types.CallToolResult:
    payload = output.model_dump(mode="json")
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
        structured_content=payload,
    )


def _visible_wiki_clause() -> Any:
    """SQL pre-filter for sensitive source links and evidence."""

    return and_(
        ~func.coalesce(func.lower(WikiPageRow.frontmatter["sensitivity"].astext), "").in_(
            SENSITIVE
        ),
        ~exists(
            select(Source.id).where(
                func.cast(Source.id, Text) == WikiPageRow.frontmatter["source_id"].astext,
                Source.sensitivity != "course",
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
                Source.sensitivity != "course",
            )
        ),
    )


async def _sensitive_source_ids(session: AsyncSession) -> set[str]:
    rows = await session.scalars(select(Source.id).where(Source.sensitivity != "course"))
    return {str(value) for value in rows}


async def _sensitive_evidence_pages(session: AsyncSession, sensitive_ids: set[str]) -> set[str]:
    if not sensitive_ids:
        return set()
    rows = await session.scalars(
        select(WikiEvidence.page_id).where(WikiEvidence.source_ref.in_(sensitive_ids))
    )
    return set(rows)


def _page_references(page: WikiPageRecord | WikiPageRow) -> set[str]:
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


def _page_frontmatter_visible(page: WikiPageRecord | WikiPageRow, sensitive_ids: set[str]) -> bool:
    frontmatter = page.frontmatter or {}
    if str(frontmatter.get("sensitivity") or "").lower() in SENSITIVE:
        return False
    return not (_page_references(page) & sensitive_ids)


async def _filter_visible_pages(
    session: AsyncSession, pages: list[WikiPageRow]
) -> list[WikiPageRow]:
    sensitive_ids = await _sensitive_source_ids(session)
    sensitive_pages = await _sensitive_evidence_pages(session, sensitive_ids)
    return [
        page
        for page in pages
        if page.id not in sensitive_pages and _page_frontmatter_visible(page, sensitive_ids)
    ]


async def _visible_page_ids(session: AsyncSession) -> set[str]:
    pages = list(await session.scalars(select(WikiPageRow)))
    return {page.id for page in await _filter_visible_pages(session, pages)}


async def _mcp_wiki_evidence(
    session: AsyncSession,
    page_id: str,
    settings: Settings,
    sensitive_ids: set[str],
) -> list[dict[str, Any]]:
    items = await _wiki_evidence(session, page_id, settings)
    return [item for item in items if str(item.get("source_id") or "") not in sensitive_ids]


def _wiki_search_item(
    page: WikiPageRow,
    *,
    snippet: str,
    evidence: list[dict[str, Any]],
    settings: Settings,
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
        "citation_anchor": f"/wiki/{page.id}",
        "citation_url": f"{settings.public_base_url}/wiki/{page.id}",
        "evidence": evidence,
        "score": 0.0,
        "rrf_score": 0.0,
        "boost": 0.0,
        "matched_by": [],
    }


def _source_search_item(
    chunk: Chunk,
    source: Source,
    *,
    snippet: str,
    settings: Settings,
) -> dict[str, Any]:
    payload = _source_payload(chunk, source, snippet=snippet, settings=settings)
    return {
        "chunk_id": payload["chunk_id"],
        "chunk_index": payload["chunk_index"],
        "text": payload["text"],
        "snippet": payload["snippet"],
        "page": payload["page"],
        "bbox": payload["bbox"],
        "citation_anchor": payload["citation_anchor"],
        "citation_url": payload["citation_url"],
        "source_id": payload["source_id"],
        "course": payload["course"],
        "kind": payload["kind"],
        "format": payload["format"],
        "status": payload["status"],
        "source": payload["source"],
        "score": 0.0,
        "rrf_score": 0.0,
        "boost": 0.0,
        "matched_by": [],
    }


class MCPTools:
    """Tool implementations bound to one running study service."""

    def __init__(self, app: Any) -> None:
        self.app = app

    @property
    def settings(self) -> Settings:
        return cast(Settings, self.app.state.settings)

    async def call(self, name: str, arguments: dict[str, Any] | None) -> BaseModel:
        if name not in TOOLS_BY_NAME:
            raise MCPToolError(
                "mcp.unsupported_tool",
                "The requested MCP tool is not supported.",
                details={"tool": name},
            )
        try:
            if name == "wiki_index":
                return await self._wiki_index(_validate(WikiIndexInput, arguments))
            if name == "wiki_search":
                return await self._wiki_search(_validate(WikiSearchInput, arguments))
            if name == "wiki_get":
                return await self._wiki_get(_validate(WikiGetInput, arguments))
            if name == "source_search":
                return await self._source_search(_validate(SourceSearchInput, arguments))
            if name == "source_get_page":
                return await self._source_get_page(_validate(SourceGetPageInput, arguments))
            if name == "wiki_lint":
                return await self._wiki_lint(_validate(WikiLintInput, arguments))
            if name == "user_profile":
                return await self._user_profile(_validate(UserProfileInput, arguments))
        except MCPToolError:
            raise
        except WikiNotFound as exc:
            raise MCPToolError(
                "mcp.not_found",
                "The requested wiki page was not found.",
                details=exc.details,
            ) from exc
        except WikiError as exc:
            if exc.status_code == 404:
                code = "mcp.not_found"
            elif exc.status_code in (401, 403):
                code = "mcp.forbidden_scope"
            elif exc.status_code == 409:
                code = "mcp.conflict"
            elif exc.status_code == 422:
                code = "mcp.validation_error"
            else:
                code = "mcp.internal_error"
            raise MCPToolError(code, exc.message, details=exc.details) from exc
        except Exception as exc:
            logger.exception("MCP tool failed", extra={"tool": name})
            raise MCPToolError(
                "mcp.internal_error",
                "The MCP tool failed.",
            ) from exc
        raise MCPToolError(
            "mcp.unsupported_tool",
            "The requested MCP tool is not supported.",
            details={"tool": name},
        )

    async def _wiki_index(self, arguments: WikiIndexInput) -> WikiIndexOutput:
        async with self.app.state.db.session() as session:
            rows = list(
                await session.scalars(
                    select(WikiPageRow).order_by(
                        WikiPageRow.course,
                        WikiPageRow.type,
                        WikiPageRow.title,
                    )
                )
            )
            visible = await _filter_visible_pages(session, rows)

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

    async def _wiki_search(self, arguments: WikiSearchInput) -> WikiSearchOutput:
        term = arguments.query.strip()
        if not term:
            raise MCPToolError(
                "mcp.validation_error",
                "The query must not be blank.",
                details={"errors": [{"loc": ["query"], "msg": "must not be blank"}]},
            )
        settings = self.settings
        async with self.app.state.db.session() as session:
            query_vector, model, degraded = await self._query_vector(session, term)
            sensitive_ids = await _sensitive_source_ids(session)
            candidate_limit = max(settings.hybrid_candidate_limit, arguments.limit)

            fts_statement = _fts_wiki_statement(
                term,
                course=arguments.course,
                limit=candidate_limit,
            ).where(_visible_wiki_clause())
            if arguments.type is not None:
                fts_statement = fts_statement.where(WikiPageRow.type == arguments.type)
            if arguments.status is not None:
                fts_statement = fts_statement.where(WikiPageRow.status == arguments.status)
            fts_rows = (await session.execute(fts_statement)).all()

            vector_rows: list[Any] = []
            if query_vector is not None:
                try:
                    vector_statement = _vector_wiki_statement(
                        query_vector,
                        model=model,
                        max_distance=settings.hybrid_max_cosine_distance,
                        course=arguments.course,
                        limit=candidate_limit,
                    ).where(_visible_wiki_clause())
                    if arguments.type is not None:
                        vector_statement = vector_statement.where(
                            WikiPageRow.type == arguments.type
                        )
                    if arguments.status is not None:
                        vector_statement = vector_statement.where(
                            WikiPageRow.status == arguments.status
                        )
                    vector_rows = list((await session.execute(vector_statement)).all())
                except Exception:
                    logger.exception("MCP wiki vector search failed")
                    await session.rollback()
                    vector_rows = []
                    degraded = _Diagnostic(
                        "embedding.index_unavailable",
                        "Semantic search could not read its index.",
                    )

            candidates: dict[str, _Candidate] = {}
            fts_keys: list[str] = []
            vector_keys: list[str] = []

            for row in fts_rows:
                page = cast(WikiPageRow, row[0])
                if not _page_frontmatter_visible(page, sensitive_ids):
                    continue
                key = f"wiki:{page.id}"
                if key not in candidates:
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
                    candidates[key] = _Candidate(
                        key=key,
                        result_type="wiki",
                        payload=_wiki_search_item(
                            page,
                            snippet=snippet,
                            evidence=await _mcp_wiki_evidence(
                                session, page.id, settings, sensitive_ids
                            ),
                            settings=settings,
                        ),
                        signals=_wiki_signals(page),
                    )
                candidates[key].matched_by.add("fulltext")
                fts_keys.append(key)

            for row in vector_rows:
                page = cast(WikiPageRow, row[0])
                if not _page_frontmatter_visible(page, sensitive_ids):
                    continue
                key = f"wiki:{page.id}"
                if key not in candidates:
                    candidates[key] = _Candidate(
                        key=key,
                        result_type="wiki",
                        payload=_wiki_search_item(
                            page,
                            snippet=_plain_snippet(f"{page.title}\n\n{page.body}", term),
                            evidence=await _mcp_wiki_evidence(
                                session, page.id, settings, sensitive_ids
                            ),
                            settings=settings,
                        ),
                        signals=_wiki_signals(page),
                    )
                candidates[key].matched_by.add("vector")
                vector_keys.append(key)

            from atlas.search import ranking_boost, reciprocal_rank_fusion

            fused = reciprocal_rank_fusion(
                [fts_keys, vector_keys],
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

            items: list[WikiSearchItem] = []
            for score, rrf_score, boost, candidate in ranked[: arguments.limit]:
                payload = dict(candidate.payload)
                payload.update(
                    {
                        "score": score,
                        "rrf_score": rrf_score,
                        "boost": boost,
                        "matched_by": sorted(candidate.matched_by),
                    }
                )
                items.append(WikiSearchItem.model_validate(payload))

            return WikiSearchOutput(
                query=term,
                degraded=degraded is not None,
                degraded_reason=degraded.code if degraded is not None else None,
                embedding_model=model,
                items=items,
            )

    async def _wiki_get(self, arguments: WikiGetInput) -> WikiGetOutput:
        wiki: WikiService = self.app.state.wiki
        page, links = await wiki.get_page(arguments.page_id)
        async with self.app.state.db.session() as session:
            sensitive_ids = await _sensitive_source_ids(session)
            sensitive_pages = await _sensitive_evidence_pages(session, sensitive_ids)
            if page.id in sensitive_pages or not _page_frontmatter_visible(page, sensitive_ids):
                raise MCPToolError(
                    "mcp.not_found",
                    "The requested wiki page was not found.",
                    details={"page_id": arguments.page_id},
                )
            visible_ids = await _visible_page_ids(session)
            filtered_links = {
                target: target_id for target, target_id in links.items() if target_id in visible_ids
            }
            evidence = await wiki.evidence(session, page.id)
            items = [
                item
                for item in evidence["items"]
                if str(item.get("source_id") or "") not in sensitive_ids
            ]
            summary = {
                **evidence["summary"],
                "total": len(items),
                "resolved": sum(1 for item in items if item.get("resolved")),
                "broken": sum(1 for item in items if not item.get("resolved")),
                "missing_evidence": not items,
            }
            detail = page_dict(page, links=filtered_links)
            detail.update(
                {
                    "citation_anchor": f"/wiki/{page.id}",
                    "citation_url": f"{self.settings.public_base_url}/wiki/{page.id}",
                    "evidence": {
                        "page_id": page.id,
                        "items": items,
                        "summary": summary,
                        "checked_at": evidence["checked_at"],
                    },
                }
            )
            return WikiGetOutput.model_validate(detail)

    async def _source_search(self, arguments: SourceSearchInput) -> SourceSearchOutput:
        term = arguments.query.strip()
        if not term:
            raise MCPToolError(
                "mcp.validation_error",
                "The query must not be blank.",
                details={"errors": [{"loc": ["query"], "msg": "must not be blank"}]},
            )
        settings = self.settings
        async with self.app.state.db.session() as session:
            query_vector, model, degraded = await self._query_vector(session, term)
            candidate_limit = max(settings.hybrid_candidate_limit, arguments.limit)

            fts_statement = _fts_chunk_statement(
                term,
                course=arguments.course,
                kind=arguments.kind,
                format_filter=arguments.format,
                limit=candidate_limit,
            )
            fts_rows = (await session.execute(fts_statement)).all()

            vector_rows: list[Any] = []
            if query_vector is not None:
                try:
                    vector_statement = _vector_chunk_statement(
                        query_vector,
                        model=model,
                        max_distance=settings.hybrid_max_cosine_distance,
                        course=arguments.course,
                        kind=arguments.kind,
                        format_filter=arguments.format,
                        limit=candidate_limit,
                    )
                    vector_rows = list((await session.execute(vector_statement)).all())
                except Exception:
                    logger.exception("MCP source vector search failed")
                    await session.rollback()
                    vector_rows = []
                    degraded = _Diagnostic(
                        "embedding.index_unavailable",
                        "Semantic search could not read its index.",
                    )

            candidates: dict[str, _Candidate] = {}
            fts_keys: list[str] = []
            vector_keys: list[str] = []

            for row in fts_rows:
                chunk = cast(Chunk, row[0])
                source = cast(Source, row[1])
                key = f"chunk:{chunk.id}"
                if key not in candidates:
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
                    candidates[key] = _Candidate(
                        key=key,
                        result_type="source",
                        payload=_source_search_item(
                            chunk, source, snippet=snippet, settings=settings
                        ),
                        signals=_source_signals(source),
                    )
                candidates[key].matched_by.add("fulltext")
                fts_keys.append(key)

            for row in vector_rows:
                chunk = cast(Chunk, row[0])
                source = cast(Source, row[1])
                key = f"chunk:{chunk.id}"
                if key not in candidates:
                    candidates[key] = _Candidate(
                        key=key,
                        result_type="source",
                        payload=_source_search_item(
                            chunk,
                            source,
                            snippet=_plain_snippet(chunk.text, term),
                            settings=settings,
                        ),
                        signals=_source_signals(source),
                    )
                candidates[key].matched_by.add("vector")
                vector_keys.append(key)

            from atlas.search import ranking_boost, reciprocal_rank_fusion

            fused = reciprocal_rank_fusion(
                [fts_keys, vector_keys],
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

            items: list[SourceSearchItem] = []
            for score, rrf_score, boost, candidate in ranked[: arguments.limit]:
                payload = dict(candidate.payload)
                payload.update(
                    {
                        "score": score,
                        "rrf_score": rrf_score,
                        "boost": boost,
                        "matched_by": sorted(candidate.matched_by),
                    }
                )
                items.append(SourceSearchItem.model_validate(payload))

            return SourceSearchOutput(
                query=term,
                degraded=degraded is not None,
                degraded_reason=degraded.code if degraded is not None else None,
                embedding_model=model,
                items=items,
            )

    async def _source_get_page(self, arguments: SourceGetPageInput) -> SourceGetPageOutput:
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
            if source is None or source.sensitivity != "course":
                raise MCPToolError(
                    "mcp.not_found",
                    "The requested source page was not found.",
                    details={"source_id": arguments.source_id, "page": arguments.page},
                )
            page = await session.scalar(
                select(SourcePage).where(
                    SourcePage.source_id == source.id,
                    SourcePage.page_number == arguments.page,
                )
            )
            if page is None:
                raise MCPToolError(
                    "mcp.not_found",
                    "The requested source page was not found.",
                    details={"source_id": arguments.source_id, "page": arguments.page},
                )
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

    async def _wiki_lint(self, arguments: WikiLintInput) -> WikiLintOutput:
        wiki: WikiService = self.app.state.wiki
        async with self.app.state.db.session() as session:
            report = await wiki.lint(session)
            pages = list(await session.scalars(select(WikiPageRow)))
            visible = await _filter_visible_pages(session, pages)
            visible_ids = {page.id for page in visible}
            course_by_id = {page.id: page.course for page in visible}
            sensitive_ids = await _sensitive_source_ids(session)

        findings: list[dict[str, Any]] = []
        for finding in report["findings"]:
            page_id = finding.get("page_id")
            if page_id is not None and page_id not in visible_ids:
                continue
            path = str(finding.get("path") or "")
            if (
                arguments.course is not None
                and page_id not in course_by_id
                and not path.startswith(f"{arguments.course}/")
            ):
                continue
            if (
                arguments.course is not None
                and page_id in course_by_id
                and course_by_id[page_id] != arguments.course
            ):
                continue
            details = finding.get("details") or {}
            if str(details.get("source_id") or "") in sensitive_ids:
                continue
            findings.append(finding)

        filtered = lint_result(findings, datetime.now(UTC))
        return WikiLintOutput.model_validate(filtered)

    async def _user_profile(self, arguments: UserProfileInput) -> UserProfileOutput:
        async with self.app.state.db.session() as session:
            user = await session.scalar(select(User).order_by(User.id).limit(1))
        return UserProfileOutput(
            language=ui_language_or_default(user.language if user is not None else None)
        )

    async def _query_vector(
        self, session: AsyncSession, term: str
    ) -> tuple[list[float] | None, str, _Diagnostic | None]:
        settings = self.settings
        embedding: EmbeddingService | None = getattr(self.app.state, "embedding", None)
        if embedding is None:
            return (
                None,
                settings.embedding_model,
                _Diagnostic(
                    "embedding.unavailable",
                    "Semantic search is unavailable right now.",
                ),
            )
        model = await embedding.active_model(session)
        try:
            indexed = await embedding.count_indexed(session, model=model)
            if indexed == 0:
                return (
                    None,
                    model,
                    _Diagnostic(
                        "embedding.index_empty",
                        "No semantic index is available yet.",
                    ),
                )
            vectors = await embedding.embed_texts(
                session,
                [term],
                model=model,
                expected_dimension=await embedding.active_dimension(session),
            )
            return vectors[0], model, None
        except EmbeddingError as exc:
            return None, model, _Diagnostic(exc.code, exc.message, exc.params)
        except Exception:
            logger.exception("MCP query embedding failed")
            await session.rollback()
            return (
                None,
                model,
                _Diagnostic(
                    "embedding.unavailable",
                    "Semantic search is unavailable right now.",
                ),
            )


def _request_scope(context: ServerRequestContext[Any]) -> str:
    request = context.request
    state = getattr(request, "state", None) if request is not None else None
    scope = getattr(state, "mcp_scope", None)
    if isinstance(scope, str) and scope in MCP_SCOPES:
        return scope
    raise MCPToolError(
        "mcp.internal_error",
        "The MCP request scope could not be established.",
    )


class MCPEndpoint:
    """ASGI endpoint that authenticates one request and delegates to the SDK."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self.tools = MCPTools(app)
        self.server: Server[Any] = Server(
            "atlas",
            version=cast(Settings, app.state.settings).version,
            instructions=(
                "ATLAS exposes read-only study tools. Start with wiki_index, then "
                "wiki_search and wiki_get. Use source_search and source_get_page "
                "when wiki evidence is insufficient. Cite source page and bbox."
            ),
            on_list_tools=self._list_tools,
            on_call_tool=self._call_tool,
        )
        self.manager = StreamableHTTPSessionManager(
            app=self.server,
            json_response=True,
            stateless=True,
        )

    async def _list_tools(
        self,
        context: ServerRequestContext[Any],
        params: types.PaginatedRequestParams | None,
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=TOOL_DEFINITIONS)

    async def _call_tool(
        self,
        context: ServerRequestContext[Any],
        params: types.CallToolRequestParams,
    ) -> types.CallToolResult:
        try:
            _request_scope(context)
            output = await self.tools.call(params.name, params.arguments)
            return _success_result(output)
        except MCPToolError as exc:
            return _error_result(exc)
        except Exception:
            logger.exception("unexpected MCP tool failure", extra={"tool": params.name})
            return _error_result(MCPToolError("mcp.internal_error", "The MCP tool failed."))

    async def _authenticate(self, authorization: str | None) -> str:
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
        try:
            async with self.app.state.db.session() as session:
                scope = await resolve_token_scope(session, token.strip())
        except Exception as exc:
            logger.exception("MCP token lookup failed")
            raise MCPAuthError(
                "mcp.internal_error",
                "The MCP token could not be checked.",
                status_code=500,
            ) from exc
        if scope is None:
            raise MCPAuthError(
                "mcp.unauthorized",
                "The bearer token is not valid.",
                status_code=401,
            )
        return scope

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return
        path_params = scope.get("path_params") or {}
        path_scope = str(path_params.get("scope") or "")
        if path_scope not in MCP_SCOPES:
            await _send_error(
                scope,
                receive,
                send,
                status_code=404,
                code="mcp.not_found",
                message="The requested MCP scope was not found.",
            )
            return

        headers = Headers(scope=scope)
        try:
            token_scope = await self._authenticate(headers.get("authorization"))
        except MCPAuthError as exc:
            await _send_error(
                scope,
                receive,
                send,
                status_code=exc.status_code,
                code=exc.code,
                message=exc.message,
                headers={"WWW-Authenticate": 'Bearer realm="atlas-mcp"'}
                if exc.status_code == 401
                else None,
            )
            return
        if token_scope != path_scope:
            await _send_error(
                scope,
                receive,
                send,
                status_code=403,
                code="mcp.forbidden_scope",
                message="This token is not valid for the requested MCP scope.",
            )
            return

        scope.setdefault("state", {})["mcp_scope"] = path_scope
        await self.manager.handle_request(scope, receive, send)


async def _send_error(
    scope: Scope,
    receive: Receive,
    send: Send,
    *,
    status_code: int,
    code: str,
    message: str,
    headers: dict[str, str] | None = None,
) -> None:
    payload = MCPErrorOutput(error=MCPErrorDetail(code=code, message=message)).model_dump(
        mode="json"
    )
    response = JSONResponse(payload, status_code=status_code, headers=headers)
    await response(scope, receive, send)
