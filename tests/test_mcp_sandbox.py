"""MCP sandbox-run contract tests: scope, sanitized results, and audit."""

from __future__ import annotations

import json
from typing import Any, cast

import pytest
from sqlalchemy import select

from atlas.db import Database
from atlas.models import AuditLog, ConceptMastery, QuizAttempt
from tests.test_mcp import error_payload, issue_token, mcp_session

RECURSIVE_SUM = (
    "def recursive_sum(n: int) -> int:\n"
    "    if n == 0:\n"
    "        return 0\n"
    "    return n + recursive_sum(n - 1)\n"
)


async def call_tool(session: Any, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    result = await session.call_tool(name, arguments)
    assert result.is_error is False, error_payload(result)
    return cast(dict[str, Any], result.structured_content)


async def test_sandbox_run_returns_sanitized_success_and_audits_the_run(
    app: Any,
    database: Database,
    fake_sandbox: Any,
) -> None:
    token = await issue_token(database, "ada")

    async with mcp_session(app, "ada", token) as session:
        result = await call_tool(
            session,
            "sandbox_run",
            {"exercise_id": "ada.recursive-sum", "code": RECURSIVE_SUM},
        )

    assert result == {
        "status": "passed",
        "feedback": "All 3 hidden tests passed.",
        "tests_passed": 3,
        "tests_failed": 0,
        "duration_ms": 12,
    }
    assert fake_sandbox.requests == [{"exercise_id": "ada.recursive-sum", "code": RECURSIVE_SUM}]

    async with database.session() as db:
        rows = list(await db.scalars(select(AuditLog).order_by(AuditLog.id)))

    run_rows = [row for row in rows if row.action == "mcp.sandbox_run"]
    assert len(run_rows) == 1
    run = run_rows[0]
    assert run.actor == "ada"
    assert run.target_type == "code_exercise"
    assert run.target_id == "ada.recursive-sum"
    assert run.details == {
        "scope": "ada",
        "course": "ada",
        "exercise_id": "ada.recursive-sum",
        "status": "passed",
        "tests_passed": 3,
        "tests_failed": 0,
        "duration_ms": 12,
    }
    assert RECURSIVE_SUM not in json.dumps(run.details)
    assert not [row for row in rows if row.action in {"mcp.quiz_grade", "quiz.attempt"}]

    tool_rows = [
        row
        for row in rows
        if row.action == "mcp.tool_call"
        and row.details.get("tool") == "sandbox_run"
        and row.details.get("status") == "ok"
    ]
    assert len(tool_rows) == 1
    assert tool_rows[0].actor == "ada"
    assert tool_rows[0].details["scope"] == "ada"
    assert tool_rows[0].details["course"] == "ada"
    assert tool_rows[0].details["exercise_id"] == "ada.recursive-sum"

    async with database.session() as db:
        assert list(await db.scalars(select(QuizAttempt))) == []
        assert list(await db.scalars(select(ConceptMastery))) == []


@pytest.mark.parametrize(
    ("status", "feedback", "tests_passed", "tests_failed", "duration_ms"),
    [
        (
            "failed",
            "2 of 3 hidden tests failed. Review the requirements and try again.",
            1,
            2,
            12,
        ),
        (
            "timeout",
            "Your code exceeded the 5 s sandbox time limit.",
            0,
            3,
            5000,
        ),
        (
            "violation",
            "Network access is disabled in the code sandbox.",
            0,
            3,
            8,
        ),
    ],
)
async def test_sandbox_run_returns_failed_timeout_and_violation_results_without_raw_output(
    app: Any,
    database: Database,
    fake_sandbox: Any,
    status: str,
    feedback: str,
    tests_passed: int,
    tests_failed: int,
    duration_ms: int,
) -> None:
    token = await issue_token(database, "ada")
    if status == "violation":
        fake_sandbox.payload = {
            "status": status,
            "feedback": feedback,
            "feedback_code": "network",
            "tests_passed": tests_passed,
            "tests_failed": tests_failed,
            "duration_ms": duration_ms,
            "output": (
                "ATLAS_SANDBOX_VIOLATION:network\n"
                "test_recursive_sum expected 10\nTraceback (most recent call last)"
            ),
        }
    else:
        fake_sandbox.status = status
        fake_sandbox.feedback = feedback
        fake_sandbox.tests_passed = tests_passed
        fake_sandbox.tests_failed = tests_failed
        fake_sandbox.duration_ms = duration_ms

    async with mcp_session(app, "ada", token) as session:
        result = await call_tool(
            session,
            "sandbox_run",
            {"exercise_id": "ada.recursive-sum", "code": RECURSIVE_SUM},
        )

    assert result == {
        "status": status,
        "feedback": feedback,
        "tests_passed": tests_passed,
        "tests_failed": tests_failed,
        "duration_ms": duration_ms,
    }
    serialized = json.dumps(result)
    assert "output" not in result
    assert "ATLAS_SANDBOX_VIOLATION" not in serialized
    assert "test_recursive_sum" not in serialized
    assert "Traceback" not in serialized

    async with database.session() as db:
        assert list(await db.scalars(select(QuizAttempt))) == []
        assert list(await db.scalars(select(ConceptMastery))) == []
        actions = list(await db.scalars(select(AuditLog.action)))
    assert "mcp.quiz_grade" not in actions
    assert "quiz.attempt" not in actions


async def test_sandbox_run_rejects_cross_course_and_atlas_tokens(
    app: Any,
    database: Database,
    fake_sandbox: Any,
) -> None:
    euler_token = await issue_token(database, "euler")
    atlas_token = await issue_token(database, "atlas")

    async with mcp_session(app, "euler", euler_token) as session:
        cross_course = await session.call_tool(
            "sandbox_run",
            {"exercise_id": "ada.recursive-sum", "code": RECURSIVE_SUM},
        )
    cross_error = error_payload(cross_course)
    assert cross_error["code"] == "mcp.forbidden_scope"
    assert cross_error["details"] == {
        "scope": "euler",
        "action": "sandbox_run",
        "course": "ada",
        "exercise_id": "ada.recursive-sum",
    }

    async with mcp_session(app, "atlas", atlas_token) as session:
        atlas_call = await session.call_tool(
            "sandbox_run",
            {"exercise_id": "ada.recursive-sum", "code": RECURSIVE_SUM},
        )
    atlas_error = error_payload(atlas_call)
    assert atlas_error["code"] == "mcp.forbidden_scope"
    assert atlas_error["details"] == {"scope": "atlas", "action": "sandbox_run"}

    assert fake_sandbox.requests == []

    async with database.session() as db:
        rows = list(
            await db.scalars(
                select(AuditLog).where(AuditLog.action == "mcp.tool_call").order_by(AuditLog.id)
            )
        )
    denied = [
        row
        for row in rows
        if row.details.get("tool") == "sandbox_run" and row.details.get("scope") == "euler"
    ]
    assert len(denied) == 1
    assert denied[0].details == {
        "scope": "euler",
        "tool": "sandbox_run",
        "status": "error",
        "exercise_id": "ada.recursive-sum",
        "course": "ada",
        "error_code": "mcp.forbidden_scope",
    }


async def test_sandbox_run_rejects_unregistered_study_and_runner_exercises(
    app: Any,
    database: Database,
    fake_sandbox: Any,
) -> None:
    token = await issue_token(database, "ada")

    async with mcp_session(app, "ada", token) as session:
        unknown = await session.call_tool(
            "sandbox_run",
            {"exercise_id": "ada.not-registered", "code": RECURSIVE_SUM},
        )
        unknown_error = error_payload(unknown)
        assert unknown_error["code"] == "mcp.not_found"
        assert unknown_error["details"] == {"exercise_id": "ada.not-registered"}
        assert fake_sandbox.requests == []

        fake_sandbox.forbidden_ids = {"ada.recursive-sum"}
        unavailable = await session.call_tool(
            "sandbox_run",
            {"exercise_id": "ada.recursive-sum", "code": RECURSIVE_SUM},
        )
    unavailable_error = error_payload(unavailable)
    assert unavailable_error["code"] == "mcp.not_found"
    assert unavailable_error["details"] == {"exercise_id": "ada.recursive-sum"}
    assert fake_sandbox.requests == [{"exercise_id": "ada.recursive-sum", "code": RECURSIVE_SUM}]


@pytest.mark.parametrize(
    ("arguments", "details"),
    [
        (
            {"exercise_id": "ada.recursive-sum", "code": "   "},
            {"exercise_id": "ada.recursive-sum"},
        ),
        (
            {"exercise_id": "ada.recursive-sum", "code": "é" * 8000},
            {"exercise_id": "ada.recursive-sum", "max_bytes": 8000},
        ),
    ],
)
async def test_sandbox_run_rejects_invalid_code_before_calling_the_runner(
    app: Any,
    database: Database,
    fake_sandbox: Any,
    arguments: dict[str, Any],
    details: dict[str, Any],
) -> None:
    token = await issue_token(database, "ada")

    async with mcp_session(app, "ada", token) as session:
        result = await session.call_tool("sandbox_run", arguments)

    error = error_payload(result)
    assert error["code"] == "mcp.validation_error"
    assert error["details"] == details
    assert fake_sandbox.requests == []


async def test_sandbox_run_rejects_a_malformed_exercise_id_through_the_schema(
    app: Any,
    database: Database,
    fake_sandbox: Any,
) -> None:
    token = await issue_token(database, "ada")

    async with mcp_session(app, "ada", token) as session:
        result = await session.call_tool(
            "sandbox_run",
            {"exercise_id": "../ada.recursive-sum", "code": RECURSIVE_SUM},
        )

    error = error_payload(result)
    assert error["code"] == "mcp.validation_error"
    assert error["details"]["errors"][0]["loc"] == ["exercise_id"]
    assert fake_sandbox.requests == []


async def test_sandbox_run_reports_an_unreachable_runner_without_raw_details(
    app: Any,
    database: Database,
    fake_sandbox: Any,
) -> None:
    token = await issue_token(database, "ada")
    fake_sandbox.raise_connection = True

    async with mcp_session(app, "ada", token) as session:
        result = await session.call_tool(
            "sandbox_run",
            {"exercise_id": "ada.recursive-sum", "code": RECURSIVE_SUM},
        )

    error = error_payload(result)
    assert error["code"] == "mcp.internal_error"
    assert error["message"] == "The code sandbox is unavailable right now."
    assert error["details"] == {"exercise_id": "ada.recursive-sum"}
    assert "connection refused" not in json.dumps(error)
