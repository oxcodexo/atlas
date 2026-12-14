from __future__ import annotations

import json
from typing import Any

from atlas.golden_run import (
    AuditEvent,
    QuestionResult,
    RunRecord,
    ToolCall,
    assign_tools,
    parse_audit_events,
    percentile,
    render_comparison,
    render_markdown,
    summarize,
)
from atlas.golden_set import AnswerScore, CitationCheck, KeyPointCheck


def citation(
    *,
    valid: bool = True,
    matches_reference: bool = True,
    source_id: str = "7e27a6ba-8adf-4fc9-a9b6-86966d86484e",
    page: int = 8,
    problem: str | None = None,
) -> CitationCheck:
    return CitationCheck(
        url=f"/sources/{source_id}?page={page}",
        source_id=source_id,
        page=page,
        source_title="Python Bases et boucles",
        valid=valid,
        problem=problem,
        matches_reference=matches_reference,
    )


def result(
    question_id: str,
    *,
    correct: bool = True,
    coverage: float = 1.0,
    latency: float = 1.0,
    citations: tuple[CitationCheck, ...] = (),
    tools: tuple[ToolCall, ...] = (),
    error: str | None = None,
    answer: str = "Une réponse.",
) -> QuestionResult:
    points = (
        KeyPointCheck(id="K1", text="Point one.", matched=True, phrase="une réponse"),
        KeyPointCheck(
            id="K2",
            text="Point two.",
            matched=correct,
            phrase="une réponse" if correct else None,
        ),
    )
    return QuestionResult(
        id=question_id,
        question=f"Question {question_id} ?",
        language="fr",
        difficulty="easy",
        concept_ids=("ada.concept.variables",),
        reference_answer="Réponse de référence.",
        answer=answer,
        error=error,
        attempts=1,
        started_at="2026-12-13T10:00:00Z",
        finished_at="2026-12-13T10:00:01Z",
        latency_seconds=latency,
        score=AnswerScore(coverage=coverage, correct=correct, points=points),
        citations=citations,
        tools=tools,
    )


def record(*results: QuestionResult) -> RunRecord:
    return RunRecord(
        schema="atlas/golden-run/v1",
        run_id="run-1",
        started_at="2026-12-13T10:00:00Z",
        finished_at="2026-12-13T10:01:00Z",
        metadata={
            "golden_set": {"version": 1, "sha256": "a" * 64, "question_count": len(results)},
            "model": {"provider": "ninerouter", "configured": "gemini/gemini-3.5-flash-lite"},
            "prompt": {"path": "docker/openclaw/workspace-ada/AGENTS.md", "sha256": "b" * 64},
        },
        questions=tuple(results),
    )


def test_assign_tools_uses_non_overlapping_question_windows() -> None:
    windows = [("ada-gs-01", 10.0, 20.0), ("ada-gs-02", 30.0, 40.0)]
    events = [
        AuditEvent(created_at=10.0, actor="ada", tool="wiki_index", status="ok"),
        AuditEvent(created_at=19.9, actor="ada", tool="source_search", status="ok"),
        AuditEvent(created_at=25.0, actor="ada", tool="wiki_search", status="ok"),
        AuditEvent(created_at=30.0, actor="ada", tool="source_get_page", status="ok"),
        AuditEvent(created_at=41.0, actor="ada", tool="wiki_get", status="ok"),
    ]

    assigned = assign_tools(windows, events)

    assert [tool.tool for tool in assigned["ada-gs-01"]] == ["wiki_index", "source_search"]
    assert [tool.tool for tool in assigned["ada-gs-02"]] == ["source_get_page"]
    assert [tool.tool for tool in assigned.get("ada-gs-03", ())] == []


def test_summarize_reports_accuracy_citations_tools_and_failures() -> None:
    results = [
        result(
            "ada-gs-01",
            citations=(citation(),),
            tools=(
                ToolCall(tool="wiki_search", status="ok"),
                ToolCall(tool="source_get_page", status="error", error_code="mcp.not_found"),
            ),
            latency=2.0,
        ),
        result(
            "ada-gs-02",
            correct=False,
            coverage=0.5,
            citations=(citation(valid=False, matches_reference=False, problem="source_not_found"),),
            latency=6.0,
        ),
    ]

    summary = summarize(results)

    assert summary.attempted == 2
    assert summary.answered == 2
    assert summary.correct == 1
    assert summary.accuracy == 0.5
    assert summary.mean_coverage == 0.75
    assert summary.citation_count == 2
    assert summary.valid_citations == 1
    assert summary.invalid_citations == 1
    assert summary.reference_hits == 1
    assert summary.answers_with_reference == 1
    assert summary.citation_validity == 0.5
    assert summary.reference_hit_rate == 0.5
    assert summary.tool_calls == 2
    assert summary.failed_tool_calls == 1
    assert summary.tool_histogram == {"source_get_page": 1, "wiki_search": 1}
    assert summary.latency_mean == 4.0
    assert summary.latency_max == 6.0
    assert any("ada-gs-02" in failure for failure in summary.failures)
    assert summary.failure_count == len(summary.failures)


def test_summarize_reports_gateway_errors_and_missing_answers() -> None:
    results = [
        result(
            "ada-gs-01",
            correct=False,
            coverage=0.0,
            error="gateway returned 503",
            answer="",
            latency=0.5,
        )
    ]

    summary = summarize(results)

    assert summary.answered == 0
    assert summary.correct == 0
    assert summary.accuracy == 0.0
    assert any("gateway returned 503" in failure for failure in summary.failures)


def test_summarize_flags_answers_without_a_reference_citation() -> None:
    summary = summarize([result("ada-gs-01", citations=(citation(matches_reference=False),))])

    assert any("reference citation" in failure for failure in summary.failures)


def test_percentile_handles_empty_and_ordered_values() -> None:
    assert percentile([], 50) == 0.0
    assert percentile([1.0], 95) == 1.0
    assert percentile([1.0, 2.0, 3.0, 4.0], 50) == 2.0
    assert percentile([1.0, 2.0, 3.0, 4.0], 95) == 4.0


def test_parse_audit_events_reads_psql_json() -> None:
    payload = json.dumps(
        [
            {
                "created_at": 1765620000.25,
                "actor": "ada",
                "tool": "source_get_page",
                "status": "ok",
                "error_code": None,
                "source_id": "7e27a6ba-8adf-4fc9-a9b6-86966d86484e",
                "page": 8,
            }
        ]
    )

    assert parse_audit_events(payload) == [
        AuditEvent(
            created_at=1765620000.25,
            actor="ada",
            tool="source_get_page",
            status="ok",
            error_code=None,
            source_id="7e27a6ba-8adf-4fc9-a9b6-86966d86484e",
            page=8,
        )
    ]


def test_run_record_round_trips_through_json() -> None:
    original = record(result("ada-gs-01", citations=(citation(),)))
    data = original.to_dict()

    assert data["schema"] == "atlas/golden-run/v1"
    assert data["summary"]["accuracy"] == 1.0
    restored = RunRecord.from_dict(json.loads(json.dumps(data)))

    assert restored == original


def test_run_record_preserves_answer_whitespace_through_json() -> None:
    original = record(result("ada-gs-01", answer="  first line\n    indented line\n"))

    restored = RunRecord.from_dict(original.to_dict())

    assert restored.questions[0].answer == "  first line\n    indented line\n"


def test_render_markdown_contains_summary_failures_tools_and_details() -> None:
    markdown = render_markdown(
        record(
            result(
                "ada-gs-01",
                correct=False,
                coverage=0.5,
                citations=(citation(),),
                tools=(ToolCall(tool="wiki_search", status="ok"),),
            )
        )
    )

    assert "# ADA golden-set run run-1" in markdown
    assert "## Summary" in markdown
    assert "Answer accuracy" in markdown
    assert "## Failures" in markdown
    assert "ada-gs-01" in markdown
    assert "## Tool use" in markdown
    assert "wiki_search" in markdown
    assert "## Per-question detail" in markdown
    assert "Réponse de référence." in markdown


def test_render_markdown_titles_the_run_with_its_course() -> None:
    run = record(result("euler-gs-01"))
    run.metadata["course"] = "euler"

    markdown = render_markdown(run)

    assert markdown.startswith("# EULER golden-set run run-1")


def test_render_markdown_shows_the_observed_gateway_models() -> None:
    run = record(result("ada-gs-01"))
    run.metadata["model"]["observed"] = {
        "ada-gs-01": {"provider": "ninerouter", "model": "gemini/gemini-3.5-flash-lite"}
    }

    markdown = render_markdown(run)

    assert "Observed models: ninerouter/gemini/gemini-3.5-flash-lite" in markdown


def test_render_comparison_puts_metric_rows_and_run_columns_side_by_side() -> None:
    first = record(result("ada-gs-01", latency=1.0))
    second = RunRecord(
        schema="atlas/golden-run/v1",
        run_id="run-2",
        started_at="2026-12-13T11:00:00Z",
        finished_at="2026-12-13T11:01:00Z",
        metadata={"model": {"configured": "gemini/other"}},
        questions=(result("ada-gs-01", correct=False, coverage=0.0, latency=3.0),),
    )

    markdown = render_comparison([first, second])

    assert "| Metric | run-1 | run-2 |" in markdown
    assert "| Question filter | all | all |" in markdown
    assert "| Accuracy | 1.000 | 0.000 |" in markdown
    assert "| Mean latency (s) | 1.00 | 3.00 |" in markdown
    assert "gemini/other" in markdown


def test_run_record_from_dict_rejects_unknown_schema() -> None:
    data: dict[str, Any] = record(result("ada-gs-01")).to_dict()
    data["schema"] = "atlas/golden-run/v0"

    try:
        RunRecord.from_dict(data)
    except ValueError as error:
        assert "atlas/golden-run/v1" in str(error)
    else:  # pragma: no cover - the assertion above fails first
        raise AssertionError("unknown schema was accepted")
