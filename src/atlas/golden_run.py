"""Run records, summaries, and reports for the manual ADA golden-set harness.

The runner script owns all network and container access. This module is the
offline contract used by tests and by the ``report``/``compare`` commands, so a
saved run can be re-rendered or compared without calling a model again.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, cast

from atlas.golden_set import AnswerScore, CitationCheck, KeyPointCheck

RUN_SCHEMA = "atlas/golden-run/v1"


@dataclass(frozen=True)
class ToolCall:
    tool: str
    status: str = ""
    error_code: str | None = None
    source_id: str | None = None
    page: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "status": self.status,
            "error_code": self.error_code,
            "source_id": self.source_id,
            "page": self.page,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ToolCall:
        return cls(
            tool=_required_text(data.get("tool"), "tool"),
            status=_optional_text(data.get("status")) or "",
            error_code=_optional_text(data.get("error_code")),
            source_id=_optional_text(data.get("source_id")),
            page=_optional_int(data.get("page")),
        )


@dataclass(frozen=True)
class AuditEvent:
    created_at: float
    actor: str
    tool: str
    status: str = ""
    error_code: str | None = None
    source_id: str | None = None
    page: int | None = None


def parse_audit_events(payload: str) -> list[AuditEvent]:
    """Parse the ``psql`` JSON payload into audit events."""

    try:
        raw = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ValueError(f"audit payload is not valid JSON: {exc}") from exc
    if not isinstance(raw, list):
        raise ValueError("audit payload must be a JSON list")
    events: list[AuditEvent] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f"audit payload row {index} must be an object")
        row = cast(dict[str, Any], item)
        created_at = row.get("created_at")
        if not isinstance(created_at, (int, float)) or isinstance(created_at, bool):
            raise ValueError(f"audit payload row {index} has no numeric created_at")
        events.append(
            AuditEvent(
                created_at=float(created_at),
                actor=_optional_text(row.get("actor")) or "",
                tool=_required_text(row.get("tool"), "tool"),
                status=_optional_text(row.get("status")) or "",
                error_code=_optional_text(row.get("error_code")),
                source_id=_optional_text(row.get("source_id")),
                page=_optional_int(row.get("page")),
            )
        )
    return events


def assign_tools(
    windows: Sequence[tuple[str, float, float]],
    events: Sequence[AuditEvent],
) -> dict[str, tuple[ToolCall, ...]]:
    """Assign audit events to sequential question windows.

    Windows are expected to be non-overlapping; an event belongs to the first
    window whose closed ``[start, end]`` range contains its timestamp. The
    study audit log does not carry the per-question gateway session key, so
    concurrent ADA use can be misattributed. Run the harness when nobody else
    is using the tutor.
    """

    assigned: dict[str, list[ToolCall]] = {question_id: [] for question_id, _, _ in windows}
    for event in events:
        for question_id, start, end in windows:
            if start <= event.created_at <= end:
                assigned[question_id].append(
                    ToolCall(
                        tool=event.tool,
                        status=event.status,
                        error_code=event.error_code,
                        source_id=event.source_id,
                        page=event.page,
                    )
                )
                break
    return {question_id: tuple(tools) for question_id, tools in assigned.items()}


@dataclass(frozen=True)
class QuestionResult:
    id: str
    question: str
    language: str
    difficulty: str
    concept_ids: tuple[str, ...]
    reference_answer: str
    answer: str
    error: str | None
    attempts: int
    started_at: str
    finished_at: str
    latency_seconds: float
    score: AnswerScore
    citations: tuple[CitationCheck, ...]
    tools: tuple[ToolCall, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "question": self.question,
            "language": self.language,
            "difficulty": self.difficulty,
            "concept_ids": list(self.concept_ids),
            "reference_answer": self.reference_answer,
            "answer": self.answer,
            "error": self.error,
            "attempts": self.attempts,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "latency_seconds": self.latency_seconds,
            "score": {
                "coverage": self.score.coverage,
                "correct": self.score.correct,
                "points": [
                    {
                        "id": point.id,
                        "text": point.text,
                        "matched": point.matched,
                        "phrase": point.phrase,
                    }
                    for point in self.score.points
                ],
            },
            "citations": [
                {
                    "url": citation.url,
                    "source_id": citation.source_id,
                    "page": citation.page,
                    "source_title": citation.source_title,
                    "valid": citation.valid,
                    "problem": citation.problem,
                    "matches_reference": citation.matches_reference,
                }
                for citation in self.citations
            ],
            "tools": [tool.to_dict() for tool in self.tools],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> QuestionResult:
        raw_score = data.get("score")
        if not isinstance(raw_score, dict):
            raise ValueError(f"{data.get('id')}: score must be an object")
        score_body = cast(dict[str, Any], raw_score)
        raw_points = score_body.get("points")
        if not isinstance(raw_points, list):
            raise ValueError(f"{data.get('id')}: score.points must be a list")
        points = tuple(_point_from_dict(_mapping(item, "score point")) for item in raw_points)

        raw_citations = data.get("citations")
        if not isinstance(raw_citations, list):
            raise ValueError(f"{data.get('id')}: citations must be a list")
        citations = tuple(_citation_from_dict(_mapping(item, "citation")) for item in raw_citations)

        raw_tools = data.get("tools")
        if not isinstance(raw_tools, list):
            raise ValueError(f"{data.get('id')}: tools must be a list")
        tools = tuple(ToolCall.from_dict(_mapping(item, "tool")) for item in raw_tools)

        coverage = _required_float(score_body.get("coverage"), "score.coverage")
        correct = score_body.get("correct")
        if not isinstance(correct, bool):
            raise ValueError(f"{data.get('id')}: score.correct must be a boolean")

        raw_concepts = data.get("concept_ids")
        if not isinstance(raw_concepts, list):
            raise ValueError(f"{data.get('id')}: concept_ids must be a list")

        raw_answer = data.get("answer")
        if not isinstance(raw_answer, str):
            raise ValueError(f"{data.get('id')}: answer must be a string")

        return cls(
            id=_required_text(data.get("id"), "id"),
            question=_required_text(data.get("question"), "question"),
            language=_required_text(data.get("language"), "language"),
            difficulty=_required_text(data.get("difficulty"), "difficulty"),
            concept_ids=tuple(_required_text(item, "concept_id") for item in raw_concepts),
            reference_answer=_required_text(data.get("reference_answer"), "reference_answer"),
            answer=raw_answer,
            error=_optional_text(data.get("error")),
            attempts=_required_int(data.get("attempts"), "attempts"),
            started_at=_required_text(data.get("started_at"), "started_at"),
            finished_at=_required_text(data.get("finished_at"), "finished_at"),
            latency_seconds=_required_float(data.get("latency_seconds"), "latency_seconds"),
            score=AnswerScore(coverage=coverage, correct=correct, points=points),
            citations=citations,
            tools=tools,
        )


@dataclass(frozen=True)
class RunSummary:
    attempted: int
    answered: int
    correct: int
    accuracy: float
    mean_coverage: float
    citation_count: int
    valid_citations: int
    invalid_citations: int
    reference_hits: int
    answers_with_reference: int
    citation_validity: float
    reference_hit_rate: float
    tool_calls: int
    failed_tool_calls: int
    tool_histogram: dict[str, int]
    failure_count: int
    failures: tuple[str, ...]
    latency_mean: float
    latency_p50: float
    latency_p95: float
    latency_max: float
    error_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "attempted": self.attempted,
            "answered": self.answered,
            "correct": self.correct,
            "accuracy": self.accuracy,
            "mean_coverage": self.mean_coverage,
            "citation_count": self.citation_count,
            "valid_citations": self.valid_citations,
            "invalid_citations": self.invalid_citations,
            "reference_hits": self.reference_hits,
            "answers_with_reference": self.answers_with_reference,
            "citation_validity": self.citation_validity,
            "reference_hit_rate": self.reference_hit_rate,
            "tool_calls": self.tool_calls,
            "failed_tool_calls": self.failed_tool_calls,
            "tool_histogram": dict(self.tool_histogram),
            "failure_count": self.failure_count,
            "failures": list(self.failures),
            "latency_mean": self.latency_mean,
            "latency_p50": self.latency_p50,
            "latency_p95": self.latency_p95,
            "latency_max": self.latency_max,
            "error_count": self.error_count,
        }


def summarize(results: Sequence[QuestionResult]) -> RunSummary:
    attempted = len(results)
    answered = sum(1 for result in results if result.answer.strip())
    correct = sum(1 for result in results if result.score.correct)
    coverage = [result.score.coverage for result in results]
    latencies = [result.latency_seconds for result in results]

    citations = [citation for result in results for citation in result.citations]
    valid_citations = [citation for citation in citations if citation.valid]
    reference_hits = [
        citation for citation in citations if citation.valid and citation.matches_reference
    ]
    answers_with_reference = sum(
        1
        for result in results
        if any(citation.valid and citation.matches_reference for citation in result.citations)
    )

    tool_histogram = Counter(tool.tool for result in results for tool in result.tools)
    failed_tool_calls = sum(1 for result in results for tool in result.tools if tool.status != "ok")

    failures: list[str] = []
    for result in results:
        if result.error:
            failures.append(f"{result.id}: {result.error}")
            continue
        if not result.answer.strip():
            failures.append(f"{result.id}: empty answer")
        elif not result.score.correct:
            missing = [point.id for point in result.score.points if not point.matched]
            failures.append(f"{result.id}: missing key points {', '.join(missing)}")
        if not any(citation.valid and citation.matches_reference for citation in result.citations):
            failures.append(f"{result.id}: no valid reference citation")
        for citation in result.citations:
            if not citation.valid:
                failures.append(
                    f"{result.id}: invalid citation {citation.url} ({citation.problem})"
                )

    return RunSummary(
        attempted=attempted,
        answered=answered,
        correct=correct,
        accuracy=correct / attempted if attempted else 0.0,
        mean_coverage=sum(coverage) / attempted if attempted else 0.0,
        citation_count=len(citations),
        valid_citations=len(valid_citations),
        invalid_citations=len(citations) - len(valid_citations),
        reference_hits=len(reference_hits),
        answers_with_reference=answers_with_reference,
        citation_validity=len(valid_citations) / len(citations) if citations else 0.0,
        reference_hit_rate=answers_with_reference / attempted if attempted else 0.0,
        tool_calls=sum(tool_histogram.values()),
        failed_tool_calls=failed_tool_calls,
        tool_histogram=dict(sorted(tool_histogram.items())),
        failure_count=len(failures),
        failures=tuple(failures),
        latency_mean=sum(latencies) / attempted if attempted else 0.0,
        latency_p50=percentile(latencies, 50),
        latency_p95=percentile(latencies, 95),
        latency_max=max(latencies, default=0.0),
        error_count=sum(1 for result in results if result.error),
    )


def percentile(values: Sequence[float], rank: float) -> float:
    """Nearest-rank percentile, which is adequate for a twenty-question set."""

    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, math.ceil(rank / 100 * len(ordered)) - 1)
    return ordered[min(index, len(ordered) - 1)]


@dataclass(frozen=True)
class RunRecord:
    schema: str
    run_id: str
    started_at: str
    finished_at: str
    metadata: dict[str, Any]
    questions: tuple[QuestionResult, ...]

    @property
    def summary(self) -> RunSummary:
        return summarize(self.questions)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "run_id": self.run_id,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "metadata": self.metadata,
            "summary": self.summary.to_dict(),
            "questions": [result.to_dict() for result in self.questions],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RunRecord:
        schema = data.get("schema")
        if schema != RUN_SCHEMA:
            raise ValueError(f"run schema must be {RUN_SCHEMA}")
        metadata = data.get("metadata")
        if not isinstance(metadata, dict):
            raise ValueError("run metadata must be an object")
        raw_questions = data.get("questions")
        if not isinstance(raw_questions, list):
            raise ValueError("run questions must be a list")
        return cls(
            schema=RUN_SCHEMA,
            run_id=_required_text(data.get("run_id"), "run_id"),
            started_at=_required_text(data.get("started_at"), "started_at"),
            finished_at=_required_text(data.get("finished_at"), "finished_at"),
            metadata=cast(dict[str, Any], metadata),
            questions=tuple(
                QuestionResult.from_dict(_mapping(item, "question")) for item in raw_questions
            ),
        )


def render_markdown(record: RunRecord) -> str:
    summary = record.summary
    golden = _mapping_path(record.metadata, "golden_set")
    model = _mapping_path(record.metadata, "model")
    prompt = _mapping_path(record.metadata, "prompt")
    atlas = _mapping_path(record.metadata, "atlas")
    audit = _mapping_path(record.metadata, "audit")
    audit_status = "ok" if audit.get("ok") else f"unavailable ({audit.get('error', 'unknown')})"
    course_label = str(record.metadata.get("course") or "ada").upper()

    lines = [
        f"# {course_label} golden-set run {record.run_id}",
        "",
        f"- Started: {record.started_at}",
        f"- Finished: {record.finished_at}",
        f"- Golden set: v{golden.get('version', '?')}, "
        f"{golden.get('question_count', '?')} questions, "
        f"sha256 `{golden.get('sha256', '?')}`",
        f"- Gateway model: {model.get('gateway', '?')}",
        f"- Provider model: {model.get('provider', '?')}/{model.get('configured', '?')}",
        f"- Observed models: {_observed_models(model)}",
        f"- Prompt bundle: `{prompt.get('path', '?')}` sha256 `{prompt.get('sha256', '?')}`",
        f"- Git: `{atlas.get('git_commit', '?')}` "
        f"({'dirty' if atlas.get('git_dirty') else 'clean'})",
        f"- Audit log: {audit_status}",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Questions attempted | {summary.attempted} |",
        f"| Answered | {summary.answered} |",
        f"| Correct | {summary.correct} |",
        f"| Answer accuracy | {summary.accuracy:.3f} |",
        f"| Mean key-point coverage | {summary.mean_coverage:.3f} |",
        f"| Citations | {summary.citation_count} |",
        f"| Valid citations | {summary.valid_citations} |",
        f"| Invalid citations | {summary.invalid_citations} |",
        f"| Citation validity | {summary.citation_validity:.3f} |",
        f"| Answers with a reference citation | {summary.answers_with_reference} |",
        f"| Reference hit rate | {summary.reference_hit_rate:.3f} |",
        f"| Tool calls | {summary.tool_calls} |",
        f"| Failed tool calls | {summary.failed_tool_calls} |",
        f"| Gateway errors | {summary.error_count} |",
        f"| Failures | {summary.failure_count} |",
        f"| Latency mean (s) | {summary.latency_mean:.2f} |",
        f"| Latency p50 (s) | {summary.latency_p50:.2f} |",
        f"| Latency p95 (s) | {summary.latency_p95:.2f} |",
        f"| Latency max (s) | {summary.latency_max:.2f} |",
        "",
        "## Failures",
        "",
    ]
    if summary.failures:
        lines.extend(f"- {failure}" for failure in summary.failures)
    else:
        lines.append("No failures.")
    lines.extend(["", "## Tool use", ""])
    if summary.tool_histogram:
        lines.extend(["| Tool | Calls |", "| --- | --- |"])
        lines.extend(f"| {tool} | {count} |" for tool, count in summary.tool_histogram.items())
    else:
        lines.append("No MCP tool calls were recorded for this run.")
    lines.extend(
        [
            "",
            "## Per-question detail",
            "",
            "| ID | Difficulty | Correct | Coverage | Citations | Tools | Latency (s) |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for result in record.questions:
        valid = sum(1 for citation in result.citations if citation.valid)
        lines.append(
            f"| {result.id} | {result.difficulty} | {'yes' if result.score.correct else 'no'} | "
            f"{result.score.coverage:.2f} | {valid}/{len(result.citations)} | "
            f"{len(result.tools)} | {result.latency_seconds:.2f} |"
        )

    for result in record.questions:
        lines.extend(
            [
                "",
                f"### {result.id}",
                "",
                result.question,
                "",
                f"**Difficulty:** {result.difficulty}  ",
                f"**Concepts:** {', '.join(result.concept_ids)}  ",
                f"**Latency:** {result.latency_seconds:.2f} s  ",
                f"**Attempts:** {result.attempts}  ",
                f"**Correct:** {'yes' if result.score.correct else 'no'} "
                f"(coverage {result.score.coverage:.2f})",
                "",
                f"**Reference answer:** {result.reference_answer}",
                "",
                "**Answer:**",
                "",
            ]
        )
        answer_lines = result.answer.splitlines() or [""]
        lines.extend(f"> {line}" if line else ">" for line in answer_lines)
        if result.error:
            lines.extend(["", f"**Error:** {result.error}"])
        lines.extend(["", "**Key points:**", ""])
        for point in result.score.points:
            marker = "yes" if point.matched else "no"
            detail = f" (matched `{point.phrase}`)" if point.phrase else ""
            lines.append(f"- {marker} — {point.id}: {point.text}{detail}")
        lines.extend(["", "**Citations:**", ""])
        if result.citations:
            for citation in result.citations:
                status = (
                    f"valid, matches reference={citation.matches_reference}"
                    if citation.valid
                    else f"invalid ({citation.problem})"
                )
                title = citation.source_title or citation.source_id
                page = f"p. {citation.page}" if citation.page is not None else "no page"
                lines.append(f"- {title}, {page}: {status} — {citation.url}")
        else:
            lines.append("No source citations in the answer.")
        lines.extend(["", "**Tools:**", ""])
        if result.tools:
            for tool in result.tools:
                suffix = f" ({tool.error_code})" if tool.error_code else ""
                lines.append(f"- {tool.tool}: {tool.status}{suffix}")
        else:
            lines.append("No MCP tool calls recorded in this window.")
    lines.append("")
    return "\n".join(lines)


def render_comparison(records: Sequence[RunRecord]) -> str:
    if not records:
        raise ValueError("comparison needs at least one run")
    headers = ["Metric", *(record.run_id for record in records)]
    rows = [
        ("Golden set version", *(_golden_version(record) for record in records)),
        ("Question filter", *(_question_filter(record) for record in records)),
        ("Model", *(_model_name(record) for record in records)),
        ("Accuracy", *(f"{record.summary.accuracy:.3f}" for record in records)),
        ("Mean coverage", *(f"{record.summary.mean_coverage:.3f}" for record in records)),
        (
            "Citation validity",
            *(f"{record.summary.citation_validity:.3f}" for record in records),
        ),
        (
            "Reference hit rate",
            *(f"{record.summary.reference_hit_rate:.3f}" for record in records),
        ),
        ("Mean latency (s)", *(f"{record.summary.latency_mean:.2f}" for record in records)),
        ("Tool calls", *(str(record.summary.tool_calls) for record in records)),
        ("Failures", *(str(record.summary.failure_count) for record in records)),
    ]
    lines = [
        "# ADA golden-set comparison",
        "",
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    lines.extend("| " + " | ".join(str(value) for value in row) + " |" for row in rows)
    lines.append("")
    return "\n".join(lines)


def _golden_version(record: RunRecord) -> str:
    golden = _mapping_path(record.metadata, "golden_set")
    version = golden.get("version", "?")
    checksum = str(golden.get("sha256", ""))[:12]
    return f"v{version} ({checksum})" if checksum else f"v{version}"


def _model_name(record: RunRecord) -> str:
    model = _mapping_path(record.metadata, "model")
    return f"{model.get('provider', '?')}/{model.get('configured', '?')}"


def _question_filter(record: RunRecord) -> str:
    question_filter = _mapping_path(record.metadata, "question_filter")
    only = question_filter.get("only")
    difficulty = question_filter.get("difficulty")
    parts: list[str] = []
    if isinstance(only, list) and only:
        parts.append("only " + ",".join(str(item) for item in only))
    if isinstance(difficulty, list) and difficulty:
        parts.append("difficulty " + ",".join(str(item) for item in difficulty))
    return "; ".join(parts) or "all"


def _observed_models(model: Mapping[str, Any]) -> str:
    observed = model.get("observed")
    if not isinstance(observed, dict):
        return "not reported"
    names = {
        f"{entry.get('provider', '?')}/{entry.get('model', '?')}"
        for entry in cast(dict[str, Any], observed).values()
        if isinstance(entry, dict)
    }
    return ", ".join(sorted(names)) if names else "not reported"


def _mapping_path(metadata: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    value = metadata.get(key)
    return cast(Mapping[str, Any], value) if isinstance(value, dict) else {}


def _mapping(value: object, name: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be an object")
    return cast(Mapping[str, Any], value)


def _point_from_dict(data: Mapping[str, Any]) -> KeyPointCheck:
    matched = data.get("matched")
    if not isinstance(matched, bool):
        raise ValueError("key point matched must be a boolean")
    return KeyPointCheck(
        id=_required_text(data.get("id"), "key point id"),
        text=_required_text(data.get("text"), "key point text"),
        matched=matched,
        phrase=_optional_text(data.get("phrase")),
    )


def _citation_from_dict(data: Mapping[str, Any]) -> CitationCheck:
    valid = data.get("valid")
    matches = data.get("matches_reference")
    if not isinstance(valid, bool) or not isinstance(matches, bool):
        raise ValueError("citation valid and matches_reference must be booleans")
    return CitationCheck(
        url=_required_text(data.get("url"), "citation url"),
        source_id=_required_text(data.get("source_id"), "citation source_id"),
        page=_optional_int(data.get("page")),
        source_title=_optional_text(data.get("source_title")),
        valid=valid,
        problem=_optional_text(data.get("problem")),
        matches_reference=matches,
    )


def _required_text(value: object, name: str) -> str:
    text = _optional_text(value)
    if text is None:
        raise ValueError(f"{name} must be a non-empty string")
    return text


def _optional_text(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _required_int(value: object, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{name} must be an integer")
    return value


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    return _required_int(value, "page")


def _required_float(value: object, name: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"{name} must be a number")
    return float(value)
