"""Streamable HTTP MCP surface with scoped endpoints and bearer tokens.

The MCP boundary is deliberately separate from the browser API: it never uses
the session cookie or CSRF token, it authenticates a hashed internal bearer
token, it derives the effective tool scope from the request path, and it filters
``personal`` and ``restricted`` source material before anything reaches an
agent. The single owner token covers every path scope; legacy per-scope tokens
remain accepted.
"""

from __future__ import annotations

import contextlib
import json
import logging
import re
import uuid
from collections.abc import Awaitable, Callable, Iterator
from datetime import UTC, datetime
from typing import Any, Literal, cast

from mcp import types
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from atlas.chunking import WHOLE_PAGE_BBOX
from atlas.code_exercises import get_code_exercise
from atlas.config import Settings
from atlas.embeddings import EmbeddingError, EmbeddingService
from atlas.evidence import citation_anchor
from atlas.formats import SourceFormat
from atlas.language import LanguageSource, UserLanguage, ui_language_or_default
from atlas.mcp_tokens import resolve_token_scope
from atlas.models import (
    AuditLog,
    Chunk,
    Quiz,
    Source,
    SourcePage,
    User,
)
from atlas.models import (
    WikiPage as WikiPageRow,
)
from atlas.progress import ProgressSensitivityBlocked, ProgressService
from atlas.quizzes import QuizDifficulty, QuizMode, QuizService, SubmittedAnswer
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
from atlas.review import ReviewService, ReviewStatus, _content_text, _diff_lines
from atlas.sandbox import SandboxClient, SandboxError, SandboxStatus
from atlas.scopes import COURSE_CODES, MCP_OWNER_SCOPE, MCP_SCOPES, Course, SourceKind
from atlas.search import reciprocal_rank_fusion
from atlas.sensitivity import (
    audit_blocked,
    frontmatter_sensitivity,
    is_sensitive,
    may_leave_machine,
)
from atlas.serialization import page_dict as source_page_dict
from atlas.serialization import source_summary
from atlas.visibility import (
    attempt_is_hidden,
    filter_visible_pages,
    load_page_visibility,
    page_frontmatter_visible,
    sensitive_evidence_pages,
    sensitive_source_ids,
    visible_page_ids,
    visible_wiki_clause,
)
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

READ_ONLY_ANNOTATIONS = types.ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)
WRITE_ANNOTATIONS = types.ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=False,
)

PageType = Literal["concept", "source", "synthesis", "report", "note"]
WritablePageType = Literal["concept", "synthesis", "report", "note"]
PageStatus = Literal["draft", "approved", "deprecated"]
WikiOrigin = Literal["official", "external", "student", "ai", "mixed"]
ReviewKind = Literal["wiki_page", "quiz_item", "short_answer_grade", "exam_simulation"]
ReviewTier = Literal["normal", "exam-critical"]
ReviewDecision = Literal["approved", "rejected", "changes_requested"]
EXERCISE_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9.-]{0,80}$")


class _Input(BaseModel):
    # Chat models attach an exploratory ``reason`` annotation to tool calls.
    # Declare it in the published schema so the gateway's client-side argument
    # validator does not reject the call before it reaches this server. The
    # annotation is ignored by tools that do not use a review reason; every
    # other unknown field still fails strict validation instead of being
    # silently accepted.
    model_config = ConfigDict(extra="forbid")

    reason: str | None = None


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
    prerequisites: list[str]
    tags: list[str]
    aliases: list[str] = Field(default_factory=list)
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


class WikiEvidenceInput(_Input):
    source_id: str = Field(min_length=1, max_length=200)
    page: int = Field(ge=1)
    quote: str = Field(min_length=1)
    bbox: list[float] = Field(min_length=4, max_length=4)


class WikiApplyInput(_Input):
    page_id: str | None = Field(default=None, min_length=1, max_length=200)
    course: Course | None = None
    type: WritablePageType | None = None
    title: str | None = Field(default=None, min_length=1, max_length=300)
    body: str | None = None
    origin: WikiOrigin | None = None
    ai_generated: bool | None = None
    sources: list[WikiEvidenceInput] | None = None
    concepts: list[str] | None = None
    tags: list[str] | None = None
    exam_critical: bool | None = None


class WikiApplyPage(_Output):
    id: str
    course: str
    type: str
    title: str
    origin: str
    ai_generated: bool
    status: str
    path: str
    body: str


class WikiApplyOutput(_Output):
    action: Literal["created", "updated"]
    actor: str
    commit: str | None = None
    page: WikiApplyPage


class ReviewDiffLine(_Output):
    kind: Literal["equal", "added", "removed"]
    text: str
    old_line: int | None = None
    new_line: int | None = None


class ReviewItemDetail(_Output):
    id: str
    kind: str
    target_id: str
    course: str
    tier: str
    status: str
    title: str
    requester: str
    assignee: str | None = None
    decision: str | None = None
    decided_by: str | None = None
    decided_at: str | None = None
    reason: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    proposal: dict[str, Any] = Field(default_factory=dict)
    current: dict[str, Any] | None = None
    proposed: dict[str, Any] | None = None
    diff: list[ReviewDiffLine] = Field(default_factory=list)
    evidence: dict[str, Any] = Field(default_factory=dict)
    audit: list[dict[str, Any]] = Field(default_factory=list)
    approvals_url: str | None = None


class WikiProposeInput(_Input):
    page_id: str = Field(min_length=1, max_length=200)
    title: str | None = Field(default=None, min_length=1, max_length=300)
    body: str | None = None
    tags: list[str] | None = None
    concepts: list[str] | None = None
    sources: list[WikiEvidenceInput] | None = None
    reason: str | None = None


class WikiProposeOutput(_Output):
    actor: str
    page_id: str
    review_item: ReviewItemDetail


class ReviewSubmitInput(_Input):
    kind: ReviewKind
    target_id: str = Field(min_length=1, max_length=200)
    tier: ReviewTier = "normal"
    title: str | None = Field(default=None, min_length=1, max_length=300)
    course: Course | None = None
    assignee: str | None = Field(default=None, max_length=64)
    reason: str | None = None
    proposal: dict[str, Any] = Field(default_factory=dict)


class ReviewSubmitOutput(_Output):
    actor: str
    review_item: ReviewItemDetail


class ReviewStatusInput(_Input):
    review_item_id: str | None = Field(default=None, min_length=1, max_length=64)
    target_id: str | None = Field(default=None, min_length=1, max_length=200)
    kind: ReviewKind | None = None
    tier: ReviewTier | None = None
    status: ReviewStatus | None = None
    course: Course | None = None
    limit: int = Field(default=20, ge=1, le=50)


class ReviewStatusOutput(_Output):
    items: list[ReviewItemDetail]


class ReviewDecideInput(_Input):
    review_item_id: str = Field(min_length=1, max_length=64)
    decision: ReviewDecision
    reason: str | None = Field(
        default=None,
        max_length=4000,
        description="Required for rejected and changes_requested; audited with the decision.",
    )


class ReviewDecideOutput(_Output):
    actor: str
    decision: ReviewDecision
    review_item: ReviewItemDetail
    commit: str | None = None


class QuizGenerateInput(_Input):
    course: Course | None = Field(
        default=None,
        description="Must match the token's course when supplied; the token is authoritative.",
    )
    concept_ids: list[str] = Field(min_length=1, max_length=10)
    mode: QuizMode = "multiple_choice"
    count: int = Field(default=5, ge=1, le=20)
    difficulty: QuizDifficulty | None = None
    language: UserLanguage | None = Field(
        default=None,
        description="Request language; falls back to the account UI language.",
    )
    exam_critical: bool = False


class QuizCitation(_Output):
    source_id: str
    page: int | None = None
    quote: str
    bbox: list[float] = Field(default_factory=list)
    resolved: bool = False
    issues: list[dict[str, Any]] = Field(default_factory=list)
    citation_anchor: str | None = None
    citation_url: str | None = None
    source: dict[str, Any] | None = None
    source_page_id: str | None = None


class QuizItemDetail(_Output):
    id: str
    position: int
    mode: str
    prompt: str
    choices: list[dict[str, Any]]
    answer_key: dict[str, Any]
    starter_code: str = ""
    rationale: str
    difficulty: str
    concept_ids: list[str]
    status: str
    ai_generated: bool
    citations: list[QuizCitation]
    created_at: str | None = None
    updated_at: str | None = None


class QuizDetail(_Output):
    id: str
    course: str
    title: str
    mode: str
    status: str
    tier: str
    difficulty: str
    language: str
    language_source: str
    ai_generated: bool
    origin: str
    concept_ids: list[str]
    item_count: int
    citation_count: int
    provenance: dict[str, Any]
    created_by: str
    items: list[QuizItemDetail]
    error: dict[str, Any] | None = None
    error_detail: dict[str, Any] | None = None
    created_at: str | None = None
    updated_at: str | None = None


class QuizGenerateOutput(_Output):
    quiz: QuizDetail
    language: UserLanguage
    language_source: LanguageSource
    review_items: list[ReviewItemDetail] = Field(default_factory=list)


class QuizGetInput(_Input):
    quiz_id: uuid.UUID


class QuizGetOutput(_Output):
    quiz: QuizDetail


class QuizGradeAnswerInput(_Input):
    item_id: str = Field(min_length=1, max_length=100)
    choice_id: str | None = Field(default=None, max_length=100)
    value: str | None = Field(default=None, max_length=8000)


class QuizGradeInput(_Input):
    quiz_id: uuid.UUID
    answers: list[QuizGradeAnswerInput] = Field(max_length=100)
    duration_seconds: int = Field(default=0, ge=0)


class QuizMasteryDelta(_Output):
    concept_id: str
    before: float
    after: float
    delta: float


class QuizGradedAnswer(_Output):
    item_id: str
    position: int
    mode: str
    prompt: str
    difficulty: str
    concept_ids: list[str]
    response: dict[str, Any]
    answer_key: dict[str, Any]
    is_correct: bool
    score: float
    rationale: str
    citations: list[QuizCitation]
    mastery_delta: list[QuizMasteryDelta] = Field(default_factory=list)
    judge: dict[str, Any] | None = None
    sandbox: dict[str, Any] | None = None


class QuizAttemptDetail(_Output):
    id: str
    quiz_id: str | None = None
    course: str
    quiz_title: str
    mode: str
    score: float
    correct_count: int
    item_count: int
    duration_seconds: int
    item_ids: list[str]
    concept_ids: list[str]
    answers: list[QuizGradedAnswer]
    ai_generated: bool
    origin: str
    tier: str
    difficulty: str
    quiz_provenance: dict[str, Any]
    created_by: str
    submitted_at: str | None = None
    created_at: str | None = None


class QuizGradeOutput(_Output):
    attempt: QuizAttemptDetail


class QuizAttemptsInput(_Input):
    attempt_id: uuid.UUID | None = None
    course: Course | None = None
    quiz_id: uuid.UUID | None = None
    limit: int = Field(default=20, ge=1, le=100)


class QuizAttemptsOutput(_Output):
    items: list[QuizAttemptDetail] = Field(default_factory=list)
    attempt: QuizAttemptDetail | None = None


class QuizProgressAnswer(_Output):
    item_id: str
    choice_id: str | None = None
    value: str | None = None


class QuizProgressState(_Output):
    quiz_id: str
    course: str
    quiz_title: str
    current_item_id: str | None = None
    answers: list[QuizProgressAnswer] = Field(default_factory=list)
    started_at: str
    updated_at: str


class QuizProgressGetInput(_Input):
    quiz_id: uuid.UUID | None = None
    course: Course | None = None
    limit: int = Field(default=20, ge=1, le=100)


class QuizProgressEntry(_Output):
    quiz: QuizDetail
    progress: QuizProgressState


class QuizProgressGetOutput(_Output):
    quiz: QuizDetail | None = None
    progress: QuizProgressState | None = None
    in_progress: list[QuizProgressEntry] = Field(default_factory=list)


class QuizProgressAnswerInput(_Input):
    item_id: str = Field(min_length=1, max_length=100)
    choice_id: str | None = Field(default=None, max_length=100)
    value: str | None = Field(default=None, max_length=8000)


class QuizProgressSaveInput(_Input):
    quiz_id: uuid.UUID
    current_item_id: str | None = Field(default=None, min_length=1, max_length=100)
    answers: list[QuizProgressAnswerInput] = Field(default_factory=list, max_length=100)


class QuizProgressSaveOutput(_Output):
    quiz: QuizDetail
    progress: QuizProgressState


class SandboxRunInput(_Input):
    exercise_id: str = Field(
        min_length=1,
        max_length=81,
        pattern=EXERCISE_ID_PATTERN.pattern,
        description="A registered exercise ID; the token's course is enforced.",
    )
    # The runner enforces a 20,000-character transport guard; this tool also
    # enforces the configurable byte limit before calling it.
    code: str = Field(min_length=1, max_length=20000)


class SandboxRunOutput(_Output):
    status: SandboxStatus
    feedback: str
    tests_passed: int
    tests_failed: int
    duration_ms: int


class ProgressGetInput(_Input):
    course: Course | None = None
    recent: int = Field(default=10, ge=1, le=50)


class MasteryBands(_Output):
    weak: float
    strong: float


class MasteryEstimate(_Output):
    concept_id: str
    label: str
    course: str
    alpha: float
    beta: float
    mastery: float
    confidence: float
    band: str
    last_evidence_at: str | None = None
    attempt_count: int


class MasteryConcept(MasteryEstimate):
    prerequisites: list[MasteryEstimate] = Field(default_factory=list)


class SuggestedMasteryConcept(MasteryConcept):
    reason: str


class ProgressAttempt(_Output):
    id: str
    quiz_id: str | None = None
    quiz_title: str
    course: str
    score: float
    correct_count: int
    item_count: int
    duration_seconds: int
    concept_ids: list[str]
    band: str | None = None
    submitted_at: str | None = None


class ProgressGetOutput(_Output):
    course: str | None = None
    bands: MasteryBands
    concepts: list[MasteryConcept]
    weak_concepts: list[MasteryConcept]
    recent_attempts: list[ProgressAttempt]
    suggested_next: SuggestedMasteryConcept | None = None
    last_updated_at: str | None = None


class MasteryGetInput(_Input):
    concept_id: str | None = Field(default=None, min_length=1, max_length=200)
    course: Course | None = None


class MasterySupportingAttempt(ProgressAttempt):
    items: list[dict[str, Any]] = Field(default_factory=list)


class MasteryConceptDetail(MasteryConcept):
    prerequisite_of: list[MasteryEstimate] = Field(default_factory=list)
    supporting_attempts: list[MasterySupportingAttempt] = Field(default_factory=list)


class MasteryGetOutput(_Output):
    course: str | None = None
    bands: MasteryBands
    concepts: list[MasteryConcept] = Field(default_factory=list)
    weak_concepts: list[MasteryConcept] = Field(default_factory=list)
    concept: MasteryConceptDetail | None = None


class MCPErrorDetail(_Output):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class MCPErrorOutput(_Output):
    error: MCPErrorDetail


def _walk_json(value: Any) -> Iterator[dict[str, Any]]:
    """Yield every object embedded in a JSON-like value."""

    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from _walk_json(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk_json(item)


def _citation_targets(output: BaseModel, *, limit: int = 20) -> list[dict[str, Any]]:
    """Extract source/page pairs from a tool result without retaining text."""

    targets: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for node in _walk_json(output.model_dump(mode="json")):
        if len(targets) >= limit:
            break
        source_id = node.get("source_id")
        page = node.get("page")
        if isinstance(source_id, str) and isinstance(page, int) and not isinstance(page, bool):
            key = (source_id, page)
            if key not in seen:
                seen.add(key)
                targets.append({"source_id": source_id, "page": page})
    return targets


def _audit_target(arguments: dict[str, Any]) -> dict[str, Any]:
    """Keep only well-formed source/page identifiers from tool arguments.

    Model-supplied identifiers are not trusted: an invalid UUID or page is
    omitted so a validation failure cannot smuggle prompt text into the audit
    log.
    """

    target: dict[str, Any] = {}
    source_id = arguments.get("source_id")
    if isinstance(source_id, str):
        with contextlib.suppress(ValueError):
            target["source_id"] = str(uuid.UUID(source_id))
    quiz_id = arguments.get("quiz_id")
    if isinstance(quiz_id, str):
        with contextlib.suppress(ValueError):
            target["quiz_id"] = str(uuid.UUID(quiz_id))
    attempt_id = arguments.get("attempt_id")
    if isinstance(attempt_id, str):
        with contextlib.suppress(ValueError):
            target["attempt_id"] = str(uuid.UUID(attempt_id))
    exercise_id = arguments.get("exercise_id")
    if isinstance(exercise_id, str) and EXERCISE_ID_PATTERN.fullmatch(exercise_id):
        target["exercise_id"] = exercise_id
    page = arguments.get("page")
    if isinstance(page, int) and not isinstance(page, bool) and page >= 1:
        target["page"] = page
    return target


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
        description=(
            "Read one wiki page with provenance and resolved evidence. "
            "Local-only pages return mcp.sensitivity_blocked."
        ),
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
            "Personal and restricted sources return mcp.sensitivity_blocked."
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
            "Return only the authenticated local study account's UI language for "
            "agent fallback. No credentials, tokens, or other account data are "
            "exposed."
        ),
        input_schema=UserProfileInput.model_json_schema(),
        output_schema=UserProfileOutput.model_json_schema(),
        annotations=READ_ONLY_ANNOTATIONS,
    ),
    types.Tool(
        name="wiki_apply",
        title="Create or update a wiki draft",
        description=(
            "Create a new draft or update an existing draft in the token's course. "
            "ATLAS may write only synthesis pages. Approved and deprecated pages "
            "cannot be overwritten; use wiki_propose for approved pages."
        ),
        input_schema=WikiApplyInput.model_json_schema(),
        output_schema=WikiApplyOutput.model_json_schema(),
        annotations=WRITE_ANNOTATIONS,
    ),
    types.Tool(
        name="wiki_propose",
        title="Propose a change to an approved page",
        description=(
            "Create a diff and a pending review item for an approved wiki page "
            "without changing the page. The token's course scope applies, and "
            "ATLAS may propose changes only to synthesis pages."
        ),
        input_schema=WikiProposeInput.model_json_schema(),
        output_schema=WikiProposeOutput.model_json_schema(),
        annotations=WRITE_ANNOTATIONS,
    ),
    types.Tool(
        name="review_submit",
        title="Request a review",
        description=(
            "Submit a wiki page, quiz item, or exam simulation for review. A tutor "
            "may submit only its own course; ATLAS may submit only synthesis pages. "
            "Exam-critical items require official or external evidence."
        ),
        input_schema=ReviewSubmitInput.model_json_schema(),
        output_schema=ReviewSubmitOutput.model_json_schema(),
        annotations=WRITE_ANNOTATIONS,
    ),
    types.Tool(
        name="review_status",
        title="Read review state",
        description=(
            "Read one review item or list review items. A tutor sees only its own "
            "course; ATLAS sees every course."
        ),
        input_schema=ReviewStatusInput.model_json_schema(),
        output_schema=ReviewStatusOutput.model_json_schema(),
        annotations=READ_ONLY_ANNOTATIONS,
    ),
    types.Tool(
        name="review_decide",
        title="Decide a pending review item",
        description=(
            "Approve, reject, or request changes on a pending review item. ATLAS "
            "only: tutor tokens are rejected. Reject and Request changes require a "
            "reason, and approval is blocked while the evidence gate is unsatisfied. "
            "The decision, actor, timestamp, and reason are audited."
        ),
        input_schema=ReviewDecideInput.model_json_schema(),
        output_schema=ReviewDecideOutput.model_json_schema(),
        annotations=WRITE_ANNOTATIONS,
    ),
    types.Tool(
        name="quiz_generate",
        title="Generate a course quiz",
        description=(
            "Generate a validated quiz from approved course evidence in "
            "multiple-choice, numeric, short-answer, or code mode. Numeric items "
            "carry a stored tolerance. Short-answer items carry a reference "
            "answer, rubric, and judge contract; low-confidence grades stay "
            "provisional without updating mastery until approved. Code items use "
            "registered exercises and are graded only in the study sandbox. Only "
            "a course tutor can generate for its own course. Exam-critical "
            "quizzes remain pending human review and cannot be graded until every "
            "item is approved."
        ),
        input_schema=QuizGenerateInput.model_json_schema(),
        output_schema=QuizGenerateOutput.model_json_schema(),
        annotations=WRITE_ANNOTATIONS,
    ),
    types.Tool(
        name="quiz_get",
        title="Read a course quiz",
        description=(
            "Read one quiz and its items. ATLAS can read any course through the "
            "student-safe view, which withholds every answer_key and rationale "
            "while keeping public starter_code; unapproved quizzes return status "
            "metadata without items. A tutor can read its own course with full "
            "detail; cross-course tutor reads return mcp.forbidden_scope."
        ),
        input_schema=QuizGetInput.model_json_schema(),
        output_schema=QuizGetOutput.model_json_schema(),
        annotations=READ_ONLY_ANNOTATIONS,
    ),
    types.Tool(
        name="quiz_attempts",
        title="Read quiz attempts",
        description=(
            "Read attempt history or one graded attempt detail with answers, "
            "rationale, citations, and mastery deltas. ATLAS can read attempts "
            "across courses; a tutor can read only its own course. Attempt "
            "snapshots remain readable after their quiz is deleted."
        ),
        input_schema=QuizAttemptsInput.model_json_schema(),
        output_schema=QuizAttemptsOutput.model_json_schema(),
        annotations=READ_ONLY_ANNOTATIONS,
    ),
    types.Tool(
        name="quiz_progress_get",
        title="Read in-progress quiz state",
        description=(
            "Read durable in-progress state for one quiz, or list the student's "
            "in-progress quizzes with their safe quiz views. ATLAS can read "
            "every course; a tutor can read only its own course. Unready, "
            "unapproved, or exam-critical quizzes still pending review are "
            "blocked until every item is approved."
        ),
        input_schema=QuizProgressGetInput.model_json_schema(),
        output_schema=QuizProgressGetOutput.model_json_schema(),
        annotations=READ_ONLY_ANNOTATIONS,
    ),
    types.Tool(
        name="quiz_grade",
        title="Grade a quiz attempt",
        description=(
            "Grade a complete attempt and update mastery. Multiple-choice and "
            "numeric items are graded locally with the stored tolerance; "
            "short-answer items use the stored rubric and judge, and a "
            "low-confidence grade stays provisional for human review without "
            "updating mastery until approved; code items run the registered "
            "exercise in the study sandbox with hidden tests. Only sanitized "
            "feedback is returned: raw test output and hidden tests never cross "
            "the agent boundary. Only a course tutor can grade its own course; an "
            "exam-critical quiz is blocked until human review approves every item."
        ),
        input_schema=QuizGradeInput.model_json_schema(),
        output_schema=QuizGradeOutput.model_json_schema(),
        annotations=WRITE_ANNOTATIONS,
    ),
    types.Tool(
        name="quiz_progress_save",
        title="Save in-progress quiz state",
        description=(
            "Save durable in-progress quiz state: the current item and submitted "
            "answers so far. ATLAS-only and scoped across every course. Saving "
            "merges answers without grading, recording an attempt, or touching "
            "mastery; pending-review and unready quizzes are blocked."
        ),
        input_schema=QuizProgressSaveInput.model_json_schema(),
        output_schema=QuizProgressSaveOutput.model_json_schema(),
        annotations=WRITE_ANNOTATIONS,
    ),
    types.Tool(
        name="sandbox_run",
        title="Run a registered code exercise",
        description=(
            "Practice dry-run one registered code exercise in the study sandbox "
            "and return sanitized pass/fail feedback. It never creates a quiz "
            "attempt and never changes mastery; quiz grading must use quiz_grade. "
            "A tutor can run only exercises in its own course; raw pytest output "
            "and hidden tests are never returned."
        ),
        input_schema=SandboxRunInput.model_json_schema(),
        output_schema=SandboxRunOutput.model_json_schema(),
        annotations=WRITE_ANNOTATIONS,
    ),
    types.Tool(
        name="progress_get",
        title="Read course progress",
        description=(
            "Read mastery estimates, weak concepts, recent attempts, and the "
            "suggested next concept. A tutor sees only its own course; ATLAS can "
            "read every course."
        ),
        input_schema=ProgressGetInput.model_json_schema(),
        output_schema=ProgressGetOutput.model_json_schema(),
        annotations=READ_ONLY_ANNOTATIONS,
    ),
    types.Tool(
        name="mastery_get",
        title="Read concept mastery",
        description=(
            "Read one concept's mastery detail or list course mastery estimates. A "
            "tutor sees only its own course; ATLAS can read every course."
        ),
        input_schema=MasteryGetInput.model_json_schema(),
        output_schema=MasteryGetOutput.model_json_schema(),
        annotations=READ_ONLY_ANNOTATIONS,
    ),
]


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
    # An MCP client validates ``structuredContent`` against the tool's declared
    # success ``outputSchema`` even when ``isError`` is true. An error payload
    # has a different shape, so keep it in text content only; otherwise the
    # client replaces the real error with a schema-validation failure.
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
        is_error=True,
    )


async def _mcp_sensitivity_blocked(
    session: AsyncSession,
    *,
    target_type: str,
    target_id: str,
    sensitivity: str,
    message: str,
    **extra: Any,
) -> MCPToolError:
    """Audit one blocked MCP read and build its stable structured error."""

    await audit_blocked(
        session,
        actor="mcp",
        boundary="mcp",
        target_type=target_type,
        target_id=target_id,
        sensitivity=sensitivity,
        **extra,
    )
    return MCPToolError(
        "mcp.sensitivity_blocked",
        message,
        details={"boundary": "mcp", "sensitivity": sensitivity, **extra},
    )


def _success_result(output: BaseModel) -> types.CallToolResult:
    payload = output.model_dump(mode="json")
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
        structured_content=payload,
    )


async def _trashed_source_ids(session: AsyncSession) -> set[str]:
    rows = await session.scalars(select(Source.id).where(Source.trashed_at.is_not(None)))
    return {str(value) for value in rows}


def _strip_trashed_citations(value: Any, trashed_ids: set[str]) -> Any:
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            if key in ("citations", "sources") and isinstance(item, list):
                cleaned[key] = [
                    _strip_trashed_citations(citation, trashed_ids)
                    for citation in item
                    if not (
                        isinstance(citation, dict)
                        and str(citation.get("source_id") or "") in trashed_ids
                    )
                ]
            else:
                cleaned[key] = _strip_trashed_citations(item, trashed_ids)
        return cleaned
    if isinstance(value, list):
        return [_strip_trashed_citations(item, trashed_ids) for item in value]
    return value


def _strip_review_citations(value: Any, trashed_ids: set[str]) -> Any:
    """Strip trashed citations from review items and rebuild their diff text."""

    if isinstance(value, list):
        return [_strip_review_citations(item, trashed_ids) for item in value]
    cleaned = _strip_trashed_citations(value, trashed_ids)
    if not trashed_ids or not isinstance(cleaned, dict):
        return cleaned
    current = cleaned.get("current")
    proposed = cleaned.get("proposed")
    if isinstance(current, dict) and isinstance(proposed, dict):
        cleaned["diff"] = _diff_lines(_content_text(current), _content_text(proposed))
    elif isinstance(proposed, dict):
        cleaned["diff"] = _diff_lines(
            "",
            json.dumps(proposed, ensure_ascii=False, indent=2),
        )
    return cleaned


async def _mcp_wiki_evidence(
    session: AsyncSession,
    page_id: str,
    settings: Settings,
    hidden_source_ids: set[str],
) -> list[dict[str, Any]]:
    items = await wiki_evidence(session, page_id, settings)
    return [item for item in items if str(item.get("source_id") or "") not in hidden_source_ids]


def _wiki_search_item(
    page: WikiPageRow,
    *,
    snippet: str,
    evidence: list[dict[str, Any]],
    settings: Settings,
) -> dict[str, Any]:
    payload = wiki_payload(page, snippet=snippet, evidence=evidence, settings=settings)
    payload.pop("result_type", None)
    payload.pop("result_id", None)
    return payload


def _source_search_item(
    chunk: Chunk,
    source: Source,
    *,
    snippet: str,
    settings: Settings,
) -> dict[str, Any]:
    payload = source_payload(chunk, source, snippet=snippet, settings=settings)
    for key in ("result_type", "result_id", "evidence"):
        payload.pop(key, None)
    return payload


def _forbidden_scope(scope: str, message: str, **details: Any) -> MCPToolError:
    return MCPToolError(
        "mcp.forbidden_scope",
        message,
        details={"scope": scope, **details},
    )


def _error_code_for_status(status_code: int) -> str:
    if status_code == 404:
        return "mcp.not_found"
    if status_code in (401, 403):
        return "mcp.forbidden_scope"
    if status_code == 409:
        return "mcp.conflict"
    if status_code == 422:
        return "mcp.validation_error"
    return "mcp.internal_error"


def _mcp_review_error(exc: WikiError) -> MCPToolError:
    """Preserve the review-domain code beside the stable MCP error code."""

    return MCPToolError(
        _error_code_for_status(exc.status_code),
        exc.message,
        details={"review_error": exc.code, **exc.details},
    )


def _require_tutor(scope: str, *, action: str) -> Course:
    if scope not in COURSE_CODES:
        raise _forbidden_scope(
            scope,
            "This tool is available only to course tutors.",
            action=action,
        )
    return cast(Course, scope)


def _require_tutor_course(scope: str, course: str | None, *, action: str) -> Course:
    own = _require_tutor(scope, action=action)
    if course is not None and course != own:
        raise _forbidden_scope(
            scope,
            "This token cannot access another course.",
            action=action,
            course=course,
        )
    return own


def _read_course_scope(scope: str, course: Course | None, *, action: str) -> Course | None:
    if scope == "atlas":
        return course
    return _require_tutor_course(scope, course, action=action)


def _course_mismatch_error(
    message: str,
    *,
    msg: str,
    **details: Any,
) -> MCPToolError:
    return MCPToolError(
        "mcp.validation_error",
        message,
        details={
            "errors": [{"loc": ["course"], "msg": msg, "type": "value_error"}],
            **details,
        },
    )


def _require_page_write(scope: str, page: WikiPageRecord, *, action: str) -> None:
    if scope == "atlas":
        if page.type != "synthesis":
            raise _forbidden_scope(
                scope,
                "ATLAS can only write synthesis pages.",
                action=action,
                page_id=page.id,
                page_type=page.type,
            )
        return
    if scope in COURSE_CODES:
        if page.course != scope:
            raise _forbidden_scope(
                scope,
                "This token cannot write outside its course.",
                action=action,
                page_id=page.id,
                course=page.course,
            )
        return
    raise _forbidden_scope(scope, "This token cannot write wiki pages.", action=action)


def _require_create_write(scope: str, course: str, page_type: str) -> None:
    if scope == "atlas":
        if page_type != "synthesis":
            raise _forbidden_scope(
                scope,
                "ATLAS can only create synthesis pages.",
                action="wiki_apply",
                course=course,
                page_type=page_type,
            )
        return
    if scope in COURSE_CODES:
        if course != scope:
            raise _forbidden_scope(
                scope,
                "This token cannot write outside its course.",
                action="wiki_apply",
                course=course,
            )
        return
    raise _forbidden_scope(scope, "This token cannot write wiki pages.", action="wiki_apply")


def _review_scope_course(scope: str, item_course: str) -> None:
    if scope == "atlas" or scope == item_course:
        return
    raise _forbidden_scope(
        scope,
        "This token cannot read or write review items outside its course.",
        course=item_course,
    )


def _parse_review_item_id(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise MCPToolError(
            "mcp.validation_error",
            "review_item_id must be a UUID.",
            details={
                "errors": [
                    {
                        "loc": ["review_item_id"],
                        "msg": "must be a UUID",
                        "type": "value_error",
                    }
                ]
            },
        ) from exc


def _evidence_payload(values: list[WikiEvidenceInput] | None) -> list[dict[str, Any]] | None:
    if values is None:
        return None
    return [value.model_dump(mode="json") for value in values]


def _proposal_source_ids(value: Any) -> set[str]:
    """Collect source ids from nested review proposal evidence records."""

    return {
        source_id
        for node in _walk_json(value)
        if isinstance(source_id := node.get("source_id"), str) and source_id
    }


async def _audit_write(
    session: AsyncSession,
    *,
    actor: str,
    action: str,
    target_type: str,
    target_id: str,
    details: dict[str, Any],
) -> None:
    session.add(
        AuditLog(
            actor=actor,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=details,
        )
    )
    await session.commit()


class MCPTools:
    """Tool implementations bound to one running study service."""

    def __init__(self, app: Any) -> None:
        self.app = app

    @property
    def settings(self) -> Settings:
        return cast(Settings, self.app.state.settings)

    async def call(
        self,
        name: str,
        arguments: dict[str, Any] | None,
        *,
        scope: str | None = None,
    ) -> BaseModel:
        handlers: dict[
            str,
            tuple[type[BaseModel], Callable[[Any], Awaitable[BaseModel]]],
        ] = {
            "wiki_index": (WikiIndexInput, self._wiki_index),
            "wiki_search": (WikiSearchInput, self._wiki_search),
            "wiki_get": (WikiGetInput, self._wiki_get),
            "source_search": (SourceSearchInput, self._source_search),
            "source_get_page": (SourceGetPageInput, self._source_get_page),
            "wiki_lint": (WikiLintInput, self._wiki_lint),
            "user_profile": (UserProfileInput, self._user_profile),
        }
        scoped_handlers: dict[
            str,
            tuple[type[BaseModel], Callable[[Any, str], Awaitable[BaseModel]]],
        ] = {
            "wiki_apply": (WikiApplyInput, self._wiki_apply),
            "wiki_propose": (WikiProposeInput, self._wiki_propose),
            "review_submit": (ReviewSubmitInput, self._review_submit),
            "review_status": (ReviewStatusInput, self._review_status),
            "review_decide": (ReviewDecideInput, self._review_decide),
            "quiz_generate": (QuizGenerateInput, self._quiz_generate),
            "quiz_get": (QuizGetInput, self._quiz_get),
            "quiz_attempts": (QuizAttemptsInput, self._quiz_attempts),
            "quiz_progress_get": (QuizProgressGetInput, self._quiz_progress_get),
            "quiz_progress_save": (QuizProgressSaveInput, self._quiz_progress_save),
            "quiz_grade": (QuizGradeInput, self._quiz_grade),
            "sandbox_run": (SandboxRunInput, self._sandbox_run),
            "progress_get": (ProgressGetInput, self._progress_get),
            "mastery_get": (MasteryGetInput, self._mastery_get),
        }
        entry = handlers.get(name)
        scoped_entry = scoped_handlers.get(name)
        if entry is None and scoped_entry is None:
            raise MCPToolError(
                "mcp.unsupported_tool",
                "The requested MCP tool is not supported.",
                details={"tool": name},
            )
        try:
            if entry is not None:
                input_model, handler = entry
                return await handler(_validate(input_model, arguments))
            if scope not in MCP_SCOPES:
                raise _forbidden_scope(
                    scope or "",
                    "The write tool requires an authenticated MCP scope.",
                    tool=name,
                )
            assert scoped_entry is not None
            scoped_input, scoped_handler = scoped_entry
            return await scoped_handler(_validate(scoped_input, arguments), scope)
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
            logger.exception("MCP tool failed", extra={"tool": name})
            raise MCPToolError(
                "mcp.internal_error",
                "The MCP tool failed.",
            ) from exc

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
            sensitive_ids = await sensitive_source_ids(session)
            sensitive_pages = await sensitive_evidence_pages(session, sensitive_ids)
            hidden_source_ids = sensitive_ids | await _trashed_source_ids(session)
            candidate_limit = max(settings.hybrid_candidate_limit, arguments.limit)

            def _with_wiki_filters(statement: Any) -> Any:
                if arguments.type is not None:
                    statement = statement.where(WikiPageRow.type == arguments.type)
                if arguments.status is not None:
                    statement = statement.where(WikiPageRow.status == arguments.status)
                return statement

            fts_statement = _with_wiki_filters(
                fts_wiki_statement(
                    term,
                    course=arguments.course,
                    limit=candidate_limit,
                ).where(visible_wiki_clause())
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
                        ).where(visible_wiki_clause())
                    )
                    vector_rows = list((await session.execute(vector_statement)).all())
                except Exception:
                    logger.exception("MCP wiki vector search failed")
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
                if page.id in sensitive_pages or not page_frontmatter_visible(page, sensitive_ids):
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
                            evidence=await _mcp_wiki_evidence(
                                session, page.id, settings, hidden_source_ids
                            ),
                            settings=settings,
                        ),
                        signals=wiki_signals(page),
                    )
                candidates[key].matched_by.add("fulltext")
                fts_keys.append(key)

            for row in vector_rows:
                page = cast(WikiPageRow, row[0])
                if page.id in sensitive_pages or not page_frontmatter_visible(page, sensitive_ids):
                    continue
                key = f"wiki:{page.id}"
                if key not in candidates:
                    candidates[key] = Candidate(
                        key=key,
                        result_type="wiki",
                        payload=_wiki_search_item(
                            page,
                            snippet=plain_snippet(f"{page.title}\n\n{page.body}", term),
                            evidence=await _mcp_wiki_evidence(
                                session, page.id, settings, hidden_source_ids
                            ),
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

    async def _wiki_get(self, arguments: WikiGetInput) -> WikiGetOutput:
        wiki: WikiService = self.app.state.wiki
        page, links = await wiki.get_page(arguments.page_id)
        declared_sensitivity = frontmatter_sensitivity(page.frontmatter)
        async with self.app.state.db.session() as session:
            if is_sensitive(declared_sensitivity):
                raise await _mcp_sensitivity_blocked(
                    session,
                    target_type="wiki_page",
                    target_id=page.id,
                    sensitivity=declared_sensitivity,
                    message=(
                        "The requested wiki page is local-only and cannot be read through MCP."
                    ),
                    page_id=page.id,
                )
            sensitive_ids = await sensitive_source_ids(session)
            sensitive_pages = await sensitive_evidence_pages(session, sensitive_ids)
            hidden_source_ids = sensitive_ids | await _trashed_source_ids(session)
            if page.id in sensitive_pages or not page_frontmatter_visible(page, sensitive_ids):
                raise MCPToolError(
                    "mcp.not_found",
                    "The requested wiki page was not found.",
                    details={"page_id": arguments.page_id},
                )
            visible_ids = await visible_page_ids(session)
            filtered_links = {
                target: target_id for target, target_id in links.items() if target_id in visible_ids
            }
            evidence = await wiki.evidence(session, page.id)
            items = [
                item
                for item in evidence["items"]
                if str(item.get("source_id") or "") not in hidden_source_ids
            ]
            summary = {
                **evidence["summary"],
                "total": len(items),
                "resolved": sum(1 for item in items if item.get("resolved")),
                "broken": sum(1 for item in items if not item.get("resolved")),
                "missing_evidence": not items,
            }
            detail = _strip_trashed_citations(
                page_dict(page, links=filtered_links),
                hidden_source_ids,
            )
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

            fts_statement = fts_chunk_statement(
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
                    vector_statement = vector_chunk_statement(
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
            if source is None or source.trashed_at is not None:
                raise MCPToolError(
                    "mcp.not_found",
                    "The requested source page was not found.",
                    details={"source_id": arguments.source_id, "page": arguments.page},
                )
            if not may_leave_machine(source.sensitivity):
                raise await _mcp_sensitivity_blocked(
                    session,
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
            visible = await filter_visible_pages(session, pages)
            visible_ids = {page.id for page in visible}
            course_by_id = {page.id: page.course for page in visible}
            hidden_source_ids = await sensitive_source_ids(session) | await _trashed_source_ids(
                session
            )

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
            if str(details.get("source_id") or "") in hidden_source_ids:
                continue
            findings.append(finding)

        filtered = lint_result(findings, datetime.now(UTC))
        return WikiLintOutput.model_validate(filtered)

    async def _user_profile(self, arguments: UserProfileInput) -> UserProfileOutput:
        async with self.app.state.db.session() as session:
            user = await self._local_user(session)
        return UserProfileOutput(language=ui_language_or_default(user.language))

    def _review(self) -> ReviewService:
        settings = self.settings
        wiki: WikiService = self.app.state.wiki
        return ReviewService(settings, wiki)

    async def _guard_page_write(
        self,
        session: AsyncSession,
        page: WikiPageRecord,
        *,
        scope: str,
    ) -> None:
        if page.status == "withdrawn":
            raise MCPToolError(
                "mcp.not_found",
                "The requested wiki page was not found.",
                details={"page_id": page.id},
            )
        declared = frontmatter_sensitivity(page.frontmatter)
        if is_sensitive(declared):
            raise await _mcp_sensitivity_blocked(
                session,
                target_type="wiki_page",
                target_id=page.id,
                sensitivity=declared,
                message="This wiki page is local-only and cannot be written through MCP.",
                page_id=page.id,
                scope=scope,
            )
        sensitive_ids = await sensitive_source_ids(session)
        sensitive_pages = await sensitive_evidence_pages(session, sensitive_ids)
        if page.id in sensitive_pages or not page_frontmatter_visible(page, sensitive_ids):
            raise MCPToolError(
                "mcp.not_found",
                "The requested wiki page was not found.",
                details={"page_id": page.id},
            )

    async def _guard_evidence_sources(
        self,
        session: AsyncSession,
        sources: list[dict[str, Any]] | None,
        *,
        scope: str,
    ) -> None:
        if not sources:
            return
        for source_id in {str(source["source_id"]) for source in sources}:
            try:
                identifier = uuid.UUID(source_id)
            except ValueError:
                continue
            source = await session.get(Source, identifier)
            if source is not None and source.trashed_at is not None:
                raise MCPToolError(
                    "mcp.not_found",
                    "The evidence source was not found.",
                    details={"source_id": str(source.id), "scope": scope},
                )
            if source is not None and not may_leave_machine(source.sensitivity):
                raise await _mcp_sensitivity_blocked(
                    session,
                    target_type="source",
                    target_id=str(source.id),
                    sensitivity=source.sensitivity,
                    message=(
                        "This evidence comes from local-only material and "
                        "cannot be used through MCP."
                    ),
                    source_id=str(source.id),
                    scope=scope,
                )

    def _apply_page(self, page: WikiPageRecord) -> WikiApplyPage:
        return WikiApplyPage(
            id=page.id,
            course=page.course,
            type=page.type,
            title=page.title,
            origin=page.origin,
            ai_generated=page.ai_generated,
            status=page.status,
            path=page.path,
            body=page.body,
        )

    async def _wiki_apply(self, arguments: WikiApplyInput, scope: str) -> WikiApplyOutput:
        wiki: WikiService = self.app.state.wiki
        sources = _evidence_payload(arguments.sources)

        if arguments.page_id is not None:
            page, _links = await wiki.get_page(arguments.page_id)
            if arguments.course is not None and arguments.course != page.course:
                raise MCPToolError(
                    "mcp.validation_error",
                    "course does not match the page being updated.",
                    details={
                        "errors": [
                            {
                                "loc": ["course"],
                                "msg": "must match the page course",
                                "type": "value_error",
                            }
                        ],
                        "page_id": page.id,
                    },
                )
            if arguments.type is not None and arguments.type != page.type:
                raise MCPToolError(
                    "mcp.validation_error",
                    "type cannot be changed when updating a page.",
                    details={
                        "errors": [
                            {
                                "loc": ["type"],
                                "msg": "must match the page type",
                                "type": "value_error",
                            }
                        ],
                        "page_id": page.id,
                    },
                )
            updates = {
                "title": arguments.title,
                "body": arguments.body,
                "tags": arguments.tags,
                "concepts": arguments.concepts,
                "sources": sources,
                "origin": arguments.origin,
                "ai_generated": arguments.ai_generated,
                "exam_critical": arguments.exam_critical,
            }
            if all(value is None for value in updates.values()):
                raise MCPToolError(
                    "mcp.validation_error",
                    "At least one draft field must be supplied.",
                    details={
                        "errors": [
                            {
                                "loc": ["page_id"],
                                "msg": "no update fields were supplied",
                                "type": "value_error",
                            }
                        ]
                    },
                )
            async with self.app.state.db.session() as session:
                await self._guard_page_write(session, page, scope=scope)
                _require_page_write(scope, page, action="wiki_apply")
                if page.status != "draft":
                    raise MCPToolError(
                        "mcp.conflict",
                        "Only draft pages can be updated through MCP; use wiki_propose.",
                        details={"page_id": page.id, "status": page.status},
                    )
                await self._guard_evidence_sources(session, sources, scope=scope)
                updated, _lint, commit = await wiki.update_draft_page(
                    session,
                    actor=scope,
                    page_id=page.id,
                    title=arguments.title,
                    body=arguments.body,
                    tags=arguments.tags,
                    concepts=arguments.concepts,
                    sources=sources,
                    origin=arguments.origin,
                    ai_generated=arguments.ai_generated,
                    exam_critical=arguments.exam_critical,
                )
                await _audit_write(
                    session,
                    actor=scope,
                    action="mcp.wiki_apply",
                    target_type="wiki_page",
                    target_id=updated.id,
                    details={
                        "scope": scope,
                        "action": "updated",
                        "page_id": updated.id,
                        "status": updated.status,
                        "commit": commit,
                    },
                )
            return WikiApplyOutput(
                action="updated",
                actor=scope,
                commit=commit,
                page=self._apply_page(updated),
            )

        course = arguments.course
        if course is None and scope in COURSE_CODES:
            course = cast(Course, scope)
        if course is None or arguments.type is None or arguments.title is None:
            raise MCPToolError(
                "mcp.validation_error",
                "course, type, and title are required when page_id is not supplied.",
                details={
                    "errors": [
                        {
                            "loc": [field],
                            "msg": "is required when creating a page",
                            "type": "missing",
                        }
                        for field, value in (
                            ("course", course),
                            ("type", arguments.type),
                            ("title", arguments.title),
                        )
                        if value is None
                    ]
                },
            )
        _require_create_write(scope, course, arguments.type)
        async with self.app.state.db.session() as session:
            await self._guard_evidence_sources(session, sources, scope=scope)
            page, _lint, commit = await wiki.create_draft_page(
                session,
                actor=scope,
                course=course,
                page_type=arguments.type,
                title=arguments.title,
                body=arguments.body or "",
                origin=arguments.origin or "ai",
                ai_generated=(
                    arguments.ai_generated if arguments.ai_generated is not None else True
                ),
                sources=sources or [],
                concepts=arguments.concepts or [],
                tags=arguments.tags or [],
                exam_critical=bool(arguments.exam_critical),
            )
            await _audit_write(
                session,
                actor=scope,
                action="mcp.wiki_apply",
                target_type="wiki_page",
                target_id=page.id,
                details={
                    "scope": scope,
                    "action": "created",
                    "page_id": page.id,
                    "status": page.status,
                    "commit": commit,
                },
            )
        return WikiApplyOutput(
            action="created",
            actor=scope,
            commit=commit,
            page=self._apply_page(page),
        )

    async def _wiki_propose(self, arguments: WikiProposeInput, scope: str) -> WikiProposeOutput:
        wiki: WikiService = self.app.state.wiki
        page, _links = await wiki.get_page(arguments.page_id)
        _require_page_write(scope, page, action="wiki_propose")
        if page.status != "approved":
            raise MCPToolError(
                "mcp.conflict",
                "wiki_propose only applies to approved pages; use wiki_apply for drafts.",
                details={"page_id": page.id, "status": page.status},
            )

        proposal: dict[str, Any] = {}
        if arguments.title is not None:
            proposal["title"] = arguments.title
        if arguments.body is not None:
            proposal["body"] = arguments.body
        if arguments.tags is not None:
            proposal["tags"] = arguments.tags
        if arguments.concepts is not None:
            proposal["concepts"] = arguments.concepts
        sources = _evidence_payload(arguments.sources)
        if sources is not None:
            proposal["sources"] = sources
        if not proposal:
            raise MCPToolError(
                "mcp.validation_error",
                "At least one proposed change is required.",
                details={
                    "errors": [
                        {
                            "loc": ["page_id"],
                            "msg": "no proposal fields were supplied",
                            "type": "value_error",
                        }
                    ]
                },
            )

        async with self.app.state.db.session() as session:
            await self._guard_page_write(session, page, scope=scope)
            await self._guard_evidence_sources(session, sources, scope=scope)
            item = await self._review().submit(
                session,
                actor=scope,
                kind="wiki_page",
                target_id=page.id,
                tier="normal",
                reason=arguments.reason,
                proposal=proposal,
            )
            await _audit_write(
                session,
                actor=scope,
                action="mcp.wiki_propose",
                target_type="wiki_page",
                target_id=page.id,
                details={
                    "scope": scope,
                    "page_id": page.id,
                    "review_item_id": item["id"],
                    "tier": item["tier"],
                    "status": item["status"],
                },
            )
            item = _strip_review_citations(item, await _trashed_source_ids(session))
        return WikiProposeOutput(
            actor=scope,
            page_id=page.id,
            review_item=ReviewItemDetail.model_validate(item),
        )

    async def _review_submit(self, arguments: ReviewSubmitInput, scope: str) -> ReviewSubmitOutput:
        wiki: WikiService = self.app.state.wiki
        review = self._review()
        proposal = dict(arguments.proposal or {})
        page: WikiPageRecord | None = None
        course: str | None

        if arguments.kind == "wiki_page":
            page, _links = await wiki.get_page(arguments.target_id)
            _require_page_write(scope, page, action="review_submit")
            if arguments.course is not None and arguments.course != page.course:
                raise MCPToolError(
                    "mcp.validation_error",
                    "course does not match the page being submitted.",
                    details={
                        "errors": [
                            {
                                "loc": ["course"],
                                "msg": "must match the page course",
                                "type": "value_error",
                            }
                        ],
                        "page_id": page.id,
                    },
                )
            course = page.course
        else:
            if scope not in COURSE_CODES:
                raise _forbidden_scope(
                    scope,
                    "ATLAS can only submit synthesis pages for review.",
                    action="review_submit",
                    kind=arguments.kind,
                )
            raw_course = arguments.course or proposal.get("course")
            course = str(raw_course) if isinstance(raw_course, str) else None
            if course is None and scope in COURSE_CODES:
                course = scope
            if course is None:
                raise MCPToolError(
                    "mcp.validation_error",
                    "A course is required for this review item.",
                    details={
                        "errors": [
                            {
                                "loc": ["course"],
                                "msg": "is required for this review kind",
                                "type": "missing",
                            }
                        ]
                    },
                )
            if course != scope:
                raise _forbidden_scope(
                    scope,
                    "This token cannot submit review items outside its course.",
                    action="review_submit",
                    course=course,
                )

        source_ids = _proposal_source_ids(proposal)
        async with self.app.state.db.session() as session:
            if page is not None:
                await self._guard_page_write(session, page, scope=scope)
            if source_ids:
                await self._guard_evidence_sources(
                    session,
                    [{"source_id": source_id} for source_id in source_ids],
                    scope=scope,
                )
            item = await review.submit(
                session,
                actor=scope,
                kind=arguments.kind,
                target_id=arguments.target_id,
                tier=arguments.tier,
                title=arguments.title,
                course=course,
                assignee=arguments.assignee,
                reason=arguments.reason,
                proposal=proposal,
            )
            await _audit_write(
                session,
                actor=scope,
                action="mcp.review_submit",
                target_type="review_item",
                target_id=item["id"],
                details={
                    "scope": scope,
                    "review_item_id": item["id"],
                    "kind": item["kind"],
                    "target_id": item["target_id"],
                    "course": item["course"],
                    "tier": item["tier"],
                    "status": item["status"],
                },
            )
            item = _strip_review_citations(item, await _trashed_source_ids(session))
        return ReviewSubmitOutput(
            actor=scope,
            review_item=ReviewItemDetail.model_validate(item),
        )

    async def _review_item_visible(
        self,
        session: AsyncSession,
        item: dict[str, Any],
        *,
        sensitive_ids: set[str] | None = None,
    ) -> bool:
        if item["kind"] != "wiki_page":
            return True
        try:
            page = self.app.state.wiki.repository.find(item["target_id"])
        except WikiNotFound:
            return True
        ids = sensitive_ids if sensitive_ids is not None else await sensitive_source_ids(session)
        sensitive_pages = await sensitive_evidence_pages(session, ids)
        if page.status == "withdrawn":
            return False
        return page.id not in sensitive_pages and page_frontmatter_visible(page, ids)

    async def _visible_review_item(
        self,
        session: AsyncSession,
        review: ReviewService,
        item_id: uuid.UUID,
        *,
        scope: str,
    ) -> dict[str, Any]:
        item = await review.get_item(session, item_id)
        _review_scope_course(scope, item["course"])
        if not await self._review_item_visible(session, item):
            raise MCPToolError(
                "mcp.not_found",
                "The requested review item was not found.",
                details={"review_item_id": str(item_id)},
            )
        return cast(
            dict[str, Any],
            _strip_review_citations(item, await _trashed_source_ids(session)),
        )

    def _review_item_output(
        self,
        detail: dict[str, Any],
        *,
        scope: str,
    ) -> ReviewItemDetail:
        if scope == "atlas":
            detail = {
                **detail,
                # The Approvals page stays the full-diff fallback for chat, so
                # ATLAS gets a stable link instead of assembling one from the
                # public base URL.
                "approvals_url": f"{self.settings.public_base_url.rstrip('/')}/system/approvals",
            }
            if detail.get("kind") == "quiz_item":
                # Quiz item answer keys stay out of the ATLAS token path even
                # when the proposal is mirrored in `proposed` or rendered into
                # the diff; the human Approvals page shows the full item.
                def redact(fields: dict[str, Any]) -> dict[str, Any]:
                    redacted = dict(fields)
                    if "answer_key" in redacted:
                        redacted["answer_key"] = {}
                    if "rationale" in redacted:
                        redacted["rationale"] = ""
                    return redacted

                proposal = detail.get("proposal")
                detail = {
                    **detail,
                    "proposal": redact(proposal if isinstance(proposal, dict) else {}),
                }
                proposed = detail.get("proposed")
                if isinstance(proposed, dict):
                    redacted_proposed = redact(proposed)
                    detail = {
                        **detail,
                        "proposed": redacted_proposed,
                        "diff": _diff_lines(
                            "",
                            json.dumps(redacted_proposed, ensure_ascii=False, indent=2),
                        ),
                    }
        return ReviewItemDetail.model_validate(detail)

    async def _review_status(self, arguments: ReviewStatusInput, scope: str) -> ReviewStatusOutput:
        review = self._review()
        async with self.app.state.db.session() as session:
            if arguments.review_item_id is not None:
                item_id = _parse_review_item_id(arguments.review_item_id)
                item = await self._visible_review_item(session, review, item_id, scope=scope)
                return ReviewStatusOutput(
                    items=[
                        self._review_item_output(
                            item,
                            scope=scope,
                        )
                    ]
                )

            if arguments.course is not None and scope != "atlas" and arguments.course != scope:
                raise _forbidden_scope(
                    scope,
                    "This token cannot read review items outside its course.",
                    action="review_status",
                    course=arguments.course,
                )
            course = arguments.course if scope == "atlas" else scope
            summaries = await review.list_items(
                session,
                kind=arguments.kind,
                tier=arguments.tier,
                status=arguments.status,
                course=course,
                target_id=arguments.target_id,
                limit=arguments.limit,
            )
            sensitive_ids = await sensitive_source_ids(session)
            trashed_ids = await _trashed_source_ids(session)
            items: list[ReviewItemDetail] = []
            for summary in summaries:
                detail = await review.get_item(session, uuid.UUID(summary["id"]))
                if not await self._review_item_visible(
                    session,
                    detail,
                    sensitive_ids=sensitive_ids,
                ):
                    continue
                detail = _strip_review_citations(detail, trashed_ids)
                items.append(
                    self._review_item_output(
                        detail,
                        scope=scope,
                    )
                )
            return ReviewStatusOutput(items=items)

    async def _review_decide(
        self,
        arguments: ReviewDecideInput,
        scope: str,
    ) -> ReviewDecideOutput:
        # The ATLAS token is the only approval credential: a tutor token that
        # reaches this handler (even through the ATLAS prefix) is rejected.
        if scope != "atlas":
            raise _forbidden_scope(
                scope,
                "review_decide is available only to ATLAS.",
                action="review_decide",
            )
        item_id = _parse_review_item_id(arguments.review_item_id)
        review = self._review()
        async with self.app.state.db.session() as session:
            try:
                await self._visible_review_item(session, review, item_id, scope=scope)
                decided = await review.decide(
                    session,
                    actor=scope,
                    item_id=item_id,
                    decision=arguments.decision,
                    reason=arguments.reason,
                )
            except WikiError as exc:
                raise _mcp_review_error(exc) from exc
            commit = decided.pop("commit", None)
            await _audit_write(
                session,
                actor=scope,
                action="mcp.review_decide",
                target_type="review_item",
                target_id=str(item_id),
                details={
                    "scope": scope,
                    "review_item_id": str(item_id),
                    "kind": decided["kind"],
                    "target_id": decided["target_id"],
                    "course": decided["course"],
                    "tier": decided["tier"],
                    "decision": decided["decision"],
                    "reason": arguments.reason,
                    "decided_at": decided["decided_at"],
                    "commit": commit,
                },
            )
            # Re-read after the tool audit so the returned item matches a
            # subsequent review_status read.
            updated = await self._visible_review_item(session, review, item_id, scope=scope)
        return ReviewDecideOutput(
            actor=scope,
            decision=arguments.decision,
            review_item=self._review_item_output(updated, scope=scope),
            commit=commit,
        )

    def _quizzes(self) -> QuizService:
        return QuizService(
            self.settings,
            self._review(),
            http_transport=getattr(self.app.state, "router_transport", None),
            sandbox_transport=getattr(self.app.state, "sandbox_transport", None),
        )

    def _sandbox(self) -> SandboxClient:
        return SandboxClient(
            self.settings,
            transport=getattr(self.app.state, "sandbox_transport", None),
        )

    async def _local_user(self, session: AsyncSession) -> User:
        # This deployment serves one local account; the MCP token identifies the
        # scope, not a separate user, so the account row owns language, attempts,
        # and mastery.
        user = await session.scalar(select(User).order_by(User.id).limit(1))
        if user is None:
            raise MCPToolError(
                "mcp.internal_error",
                "The local study account is not initialized.",
            )
        return user

    def _bands(self) -> MasteryBands:
        return MasteryBands.model_validate(ProgressService.bands())

    async def _load_quiz(
        self,
        session: AsyncSession,
        quiz_id: uuid.UUID,
        *,
        scope: str,
        action: str,
        allow_atlas: bool = False,
    ) -> Quiz:
        quiz = await session.get(Quiz, quiz_id)
        if quiz is None:
            raise MCPToolError(
                "mcp.not_found",
                "The requested quiz was not found.",
                details={"quiz_id": str(quiz_id)},
            )
        if not (allow_atlas and scope == "atlas") and quiz.course != scope:
            raise _forbidden_scope(
                scope,
                "This token cannot access quizzes outside its course.",
                action=action,
                course=quiz.course,
                quiz_id=str(quiz.id),
            )
        return quiz

    async def _quiz_generate(self, arguments: QuizGenerateInput, scope: str) -> QuizGenerateOutput:
        course = _require_tutor_course(scope, arguments.course, action="quiz_generate")
        async with self.app.state.db.session() as session:
            user = await self._local_user(session)
            result = await self._quizzes().generate(
                session,
                actor=scope,
                course=course,
                concept_ids=arguments.concept_ids,
                mode=arguments.mode,
                count=arguments.count,
                difficulty=arguments.difficulty,
                requested_language=arguments.language,
                ui_language=ui_language_or_default(user.language),
                exam_critical=arguments.exam_critical,
            )
            quiz_id = str(result.quiz["id"])
            trashed_ids = await _trashed_source_ids(session)
            quiz_payload = _strip_trashed_citations(result.quiz, trashed_ids)
            review_payload = _strip_review_citations(result.review_items, trashed_ids)
            await _audit_write(
                session,
                actor=scope,
                action="mcp.quiz_generate",
                target_type="quiz",
                target_id=quiz_id,
                details={
                    "scope": scope,
                    "course": course,
                    "quiz_id": quiz_id,
                    "status": result.quiz["status"],
                    "tier": result.quiz["tier"],
                    "language": result.language,
                    "language_source": result.language_source,
                    "review_items": len(result.review_items),
                },
            )
        return QuizGenerateOutput(
            quiz=QuizDetail.model_validate(quiz_payload),
            language=result.language,
            language_source=result.language_source,
            review_items=[ReviewItemDetail.model_validate(item) for item in review_payload],
        )

    async def _quiz_get(self, arguments: QuizGetInput, scope: str) -> QuizGetOutput:
        if scope != "atlas" and scope not in COURSE_CODES:
            raise _forbidden_scope(
                scope,
                "This tool is available only to ATLAS or a course tutor.",
                action="quiz_get",
            )
        async with self.app.state.db.session() as session:
            quiz = await self._load_quiz(
                session,
                arguments.quiz_id,
                scope=scope,
                action="quiz_get",
                allow_atlas=True,
            )
            detail = await self._quizzes().get_quiz(
                session,
                quiz.id,
                include_answers=scope != "atlas",
            )
            if scope == "atlas" and detail["status"] != "approved":
                # ATLAS cannot ask unapproved or exam-critical pending-review
                # questions; it only needs the status and title to point the
                # student to Approvals.
                detail["items"] = []
            detail = _strip_trashed_citations(detail, await _trashed_source_ids(session))
        return QuizGetOutput(quiz=QuizDetail.model_validate(detail))

    async def _quiz_attempts(
        self,
        arguments: QuizAttemptsInput,
        scope: str,
    ) -> QuizAttemptsOutput:
        course = _read_course_scope(scope, arguments.course, action="quiz_attempts")
        async with self.app.state.db.session() as session:
            user = await self._local_user(session)
            quizzes = self._quizzes()
            visibility = await load_page_visibility(session)
            trashed_ids = await _trashed_source_ids(session)
            if arguments.attempt_id is not None:
                attempt = await quizzes.get_attempt(
                    session,
                    attempt_id=arguments.attempt_id,
                    user_id=user.id,
                )
                if attempt_is_hidden(attempt, visibility):
                    raise MCPToolError(
                        "mcp.not_found",
                        "The requested quiz attempt was not found.",
                        details={"attempt_id": str(arguments.attempt_id)},
                    )
                if scope in COURSE_CODES and attempt["course"] != scope:
                    raise _forbidden_scope(
                        scope,
                        "This token cannot read quiz attempts outside its course.",
                        action="quiz_attempts",
                        course=attempt["course"],
                        attempt_id=str(arguments.attempt_id),
                    )
                if course is not None and attempt["course"] != course:
                    raise _course_mismatch_error(
                        "course does not match the attempt.",
                        msg="must match the attempt course",
                        attempt_id=str(arguments.attempt_id),
                        course=attempt["course"],
                    )
                attempt = _strip_trashed_citations(attempt, trashed_ids)
                return QuizAttemptsOutput(attempt=QuizAttemptDetail.model_validate(attempt))
            history = await quizzes.list_attempt_history(
                session,
                user_id=user.id,
                course=course,
                quiz_id=arguments.quiz_id,
                limit=arguments.limit,
            )
            visible_history = [
                _strip_trashed_citations(item, trashed_ids)
                for item in history
                if not attempt_is_hidden(item, visibility)
            ]
        return QuizAttemptsOutput(
            items=[QuizAttemptDetail.model_validate(item) for item in visible_history]
        )

    async def _quiz_progress_get(
        self,
        arguments: QuizProgressGetInput,
        scope: str,
    ) -> QuizProgressGetOutput:
        course = _read_course_scope(scope, arguments.course, action="quiz_progress_get")
        async with self.app.state.db.session() as session:
            user = await self._local_user(session)
            quizzes = self._quizzes()
            if arguments.quiz_id is not None:
                quiz = await self._load_quiz(
                    session,
                    arguments.quiz_id,
                    scope=scope,
                    action="quiz_progress_get",
                    allow_atlas=True,
                )
                if course is not None and quiz.course != course:
                    raise _course_mismatch_error(
                        "course does not match the quiz.",
                        msg="must match the quiz course",
                        quiz_id=str(quiz.id),
                        course=quiz.course,
                    )
                payload = await quizzes.get_progress(
                    session,
                    quiz_id=quiz.id,
                    user_id=user.id,
                )
                progress = payload["progress"]
                return QuizProgressGetOutput(
                    quiz=QuizDetail.model_validate(
                        _strip_trashed_citations(
                            payload["quiz"], await _trashed_source_ids(session)
                        )
                    ),
                    progress=(
                        QuizProgressState.model_validate(progress) if progress is not None else None
                    ),
                )
            entries = await quizzes.list_progress(
                session,
                user_id=user.id,
                course=course,
                limit=arguments.limit,
            )
            entries = _strip_trashed_citations(entries, await _trashed_source_ids(session))
        return QuizProgressGetOutput(
            in_progress=[
                QuizProgressEntry(
                    quiz=QuizDetail.model_validate(entry["quiz"]),
                    progress=QuizProgressState.model_validate(entry["progress"]),
                )
                for entry in entries
            ]
        )

    async def _quiz_progress_save(
        self,
        arguments: QuizProgressSaveInput,
        scope: str,
    ) -> QuizProgressSaveOutput:
        if scope != "atlas":
            raise _forbidden_scope(
                scope,
                "This tool is available only to ATLAS.",
                action="quiz_progress_save",
            )
        async with self.app.state.db.session() as session:
            quiz = await self._load_quiz(
                session,
                arguments.quiz_id,
                scope=scope,
                action="quiz_progress_save",
                allow_atlas=True,
            )
            user = await self._local_user(session)
            payload = await self._quizzes().save_progress(
                session,
                quiz_id=quiz.id,
                user_id=user.id,
                current_item_id=arguments.current_item_id,
                answers=[
                    SubmittedAnswer(
                        item_id=answer.item_id,
                        choice_id=answer.choice_id,
                        value=answer.value,
                    )
                    for answer in arguments.answers
                ],
            )
            payload = _strip_trashed_citations(payload, await _trashed_source_ids(session))
        return QuizProgressSaveOutput(
            quiz=QuizDetail.model_validate(payload["quiz"]),
            progress=QuizProgressState.model_validate(payload["progress"]),
        )

    async def _quiz_grade(self, arguments: QuizGradeInput, scope: str) -> QuizGradeOutput:
        _require_tutor(scope, action="quiz_grade")
        quiz_id = arguments.quiz_id
        async with self.app.state.db.session() as session:
            quiz = await self._load_quiz(
                session,
                quiz_id,
                scope=scope,
                action="quiz_grade",
            )
            user = await self._local_user(session)
            attempt = await self._quizzes().submit_attempt(
                session,
                quiz_id=quiz_id,
                user_id=user.id,
                actor=scope,
                answers=[
                    SubmittedAnswer(
                        item_id=answer.item_id,
                        choice_id=answer.choice_id,
                        value=answer.value,
                    )
                    for answer in arguments.answers
                ],
                duration_seconds=arguments.duration_seconds,
            )
            await _audit_write(
                session,
                actor=scope,
                action="mcp.quiz_grade",
                target_type="quiz",
                target_id=str(quiz_id),
                details={
                    "scope": scope,
                    "course": quiz.course,
                    "quiz_id": str(quiz_id),
                    "attempt_id": attempt["id"],
                    "score": attempt["score"],
                    "correct_count": attempt["correct_count"],
                    "item_count": attempt["item_count"],
                },
            )
            attempt = _strip_trashed_citations(attempt, await _trashed_source_ids(session))
        return QuizGradeOutput(attempt=QuizAttemptDetail.model_validate(attempt))

    async def _sandbox_run(self, arguments: SandboxRunInput, scope: str) -> SandboxRunOutput:
        course = _require_tutor(scope, action="sandbox_run")
        exercise = get_code_exercise(arguments.exercise_id)
        if exercise is None:
            raise MCPToolError(
                "mcp.not_found",
                "The requested code exercise was not found.",
                details={"exercise_id": arguments.exercise_id},
            )
        if exercise.course != course:
            raise _forbidden_scope(
                scope,
                "This token cannot run exercises outside its course.",
                action="sandbox_run",
                course=exercise.course,
                exercise_id=exercise.id,
            )

        code = arguments.code
        if not code.strip():
            raise MCPToolError(
                "mcp.validation_error",
                "The code submission must not be empty.",
                details={"exercise_id": exercise.id},
            )
        if len(code.encode("utf-8")) > self.settings.sandbox_max_code_bytes:
            raise MCPToolError(
                "mcp.validation_error",
                "The code submission is too large for the sandbox.",
                details={
                    "exercise_id": exercise.id,
                    "max_bytes": self.settings.sandbox_max_code_bytes,
                },
            )

        try:
            result = await self._sandbox().run(exercise_id=exercise.id, code=code)
        except SandboxError as exc:
            if exc.status_code == 409:
                raise MCPToolError(
                    "mcp.not_found",
                    "This code exercise is no longer registered in the sandbox.",
                    details={"exercise_id": exercise.id},
                ) from exc
            if exc.status_code == 422:
                raise MCPToolError(
                    "mcp.validation_error",
                    "The sandbox rejected this submission.",
                    details={"exercise_id": exercise.id},
                ) from exc
            raise MCPToolError(
                "mcp.internal_error",
                "The code sandbox is unavailable right now.",
                details={"exercise_id": exercise.id},
            ) from exc

        async with self.app.state.db.session() as session:
            await _audit_write(
                session,
                actor=scope,
                action="mcp.sandbox_run",
                target_type="code_exercise",
                target_id=exercise.id,
                details={
                    "scope": scope,
                    "course": course,
                    "exercise_id": exercise.id,
                    "status": result.status,
                    "tests_passed": result.tests_passed,
                    "tests_failed": result.tests_failed,
                    "duration_ms": result.duration_ms,
                },
            )
        return SandboxRunOutput(
            status=result.status,
            feedback=result.feedback,
            tests_passed=result.tests_passed,
            tests_failed=result.tests_failed,
            duration_ms=result.duration_ms,
        )

    async def _progress_get(self, arguments: ProgressGetInput, scope: str) -> ProgressGetOutput:
        course = _read_course_scope(scope, arguments.course, action="progress_get")
        async with self.app.state.db.session() as session:
            user = await self._local_user(session)
            payload = await ProgressService().overview(
                session,
                user_id=user.id,
                course=course,
                recent_limit=arguments.recent,
            )
        return ProgressGetOutput.model_validate(payload)

    async def _mastery_get(self, arguments: MasteryGetInput, scope: str) -> MasteryGetOutput:
        scope_course = _read_course_scope(scope, arguments.course, action="mastery_get")
        async with self.app.state.db.session() as session:
            user = await self._local_user(session)
            progress = ProgressService()
            if arguments.concept_id is not None:
                try:
                    concept = await progress.concept_detail(
                        session,
                        user_id=user.id,
                        concept_id=arguments.concept_id,
                    )
                except ProgressSensitivityBlocked as exc:
                    raise await _mcp_sensitivity_blocked(
                        session,
                        target_type="concept",
                        target_id=arguments.concept_id,
                        sensitivity=exc.sensitivity,
                        message=(
                            "The requested concept is local-only and cannot be read through MCP."
                        ),
                        concept_id=arguments.concept_id,
                    ) from exc
                if scope_course is not None and concept["course"] != scope_course:
                    if scope in COURSE_CODES:
                        raise _forbidden_scope(
                            scope,
                            "This token cannot read mastery outside its course.",
                            action="mastery_get",
                            course=concept["course"],
                            concept_id=arguments.concept_id,
                        )
                    raise MCPToolError(
                        "mcp.validation_error",
                        "course does not match the concept.",
                        details={
                            "errors": [
                                {
                                    "loc": ["course"],
                                    "msg": "must match the concept course",
                                    "type": "value_error",
                                }
                            ],
                            "concept_id": arguments.concept_id,
                            "course": concept["course"],
                        },
                    )
                return MasteryGetOutput(
                    course=concept["course"],
                    bands=self._bands(),
                    concept=MasteryConceptDetail.model_validate(concept),
                )
            payload = await progress.overview(
                session,
                user_id=user.id,
                course=scope_course,
            )
        return MasteryGetOutput(
            course=payload["course"],
            bands=self._bands(),
            concepts=[MasteryConcept.model_validate(item) for item in payload["concepts"]],
            weak_concepts=[
                MasteryConcept.model_validate(item) for item in payload["weak_concepts"]
            ],
        )

    async def _query_vector(
        self, session: AsyncSession, term: str
    ) -> tuple[list[float] | None, str, Diagnostic | None]:
        settings = self.settings
        embedding: EmbeddingService | None = getattr(self.app.state, "embedding", None)
        if embedding is None:
            return (
                None,
                settings.embedding_model,
                Diagnostic(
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
                    Diagnostic(
                        "embedding.index_empty",
                        "No semantic index is available yet.",
                    ),
                )
            vectors = await embedding.embed_texts(
                session,
                [term],
                model=model,
                expected_dimension=await embedding.active_dimension(session),
                actor="mcp",
            )
            return vectors[0], model, None
        except EmbeddingError as exc:
            return None, model, Diagnostic(exc.code, exc.message, exc.params)
        except Exception:
            logger.exception("MCP query embedding failed")
            await session.rollback()
            return (
                None,
                model,
                Diagnostic(
                    "embedding.unavailable",
                    "Semantic search is unavailable right now.",
                ),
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

    def _request_scope(self, context: ServerRequestContext[Any]) -> str | None:
        request = context.request
        raw_scope = getattr(request, "scope", None)
        if not isinstance(raw_scope, dict):
            return None
        value = raw_scope.get("atlas_mcp_scope")
        return value if isinstance(value, str) else None

    async def _audit_tool_call(
        self,
        scope: str | None,
        params: types.CallToolRequestParams,
        *,
        status: str,
        error_code: str | None = None,
        output: BaseModel | None = None,
    ) -> None:
        """Record metadata-only tool activity, including citation reads.

        OpenClaw audits its own agent runs and native tools. MCP tools cross a
        separate process boundary, so the study service records its half of the
        trail here. Well-formed source/page identifiers are retained, together
        with the source/page targets returned by search and wiki tools. Free
        text, credentials, and tool text output are never recorded.
        """

        arguments = params.arguments if isinstance(params.arguments, dict) else {}
        details: dict[str, Any] = {
            "scope": scope,
            "tool": params.name,
            "status": status,
            **_audit_target(arguments),
        }
        if params.name == "sandbox_run":
            exercise_id = arguments.get("exercise_id")
            if isinstance(exercise_id, str):
                exercise = get_code_exercise(exercise_id)
                if exercise is not None:
                    details["course"] = exercise.course
        if error_code is not None:
            details["error_code"] = error_code
        if output is not None and params.name in {"source_search", "wiki_search", "wiki_get"}:
            citations = _citation_targets(output)
            if citations:
                details["citations"] = citations
        try:
            async with self.app.state.db.session() as session:
                await _audit_write(
                    session,
                    actor=scope or "mcp",
                    action="mcp.tool_call",
                    target_type="mcp_tool",
                    target_id=params.name,
                    details=details,
                )
        except Exception:
            # Auditing is best-effort and must never change a tool outcome.
            logger.exception("MCP tool call audit failed", extra={"tool": params.name})

    async def _call_tool(
        self,
        context: ServerRequestContext[Any],
        params: types.CallToolRequestParams,
    ) -> types.CallToolResult:
        scope = self._request_scope(context)
        try:
            output = await self.tools.call(
                params.name,
                params.arguments,
                scope=scope,
            )
        except MCPToolError as exc:
            await self._audit_tool_call(scope, params, status="error", error_code=exc.code)
            return _error_result(exc)
        except Exception:
            logger.exception("unexpected MCP tool failure", extra={"tool": params.name})
            await self._audit_tool_call(
                scope,
                params,
                status="error",
                error_code="mcp.internal_error",
            )
            return _error_result(MCPToolError("mcp.internal_error", "The MCP tool failed."))
        await self._audit_tool_call(scope, params, status="ok", output=output)
        return _success_result(output)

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
        if token_scope != MCP_OWNER_SCOPE and token_scope != path_scope:
            await _send_error(
                scope,
                receive,
                send,
                status_code=403,
                code="mcp.forbidden_scope",
                message="This token is not valid for the requested MCP scope.",
            )
            return

        # The path scope is always the effective tool scope, including for the
        # single owner/internal token that covers every path scope.
        scope["atlas_mcp_scope"] = path_scope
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
