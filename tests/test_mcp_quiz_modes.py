"""MCP contract tests for numeric, short-answer, and code quiz modes."""

from __future__ import annotations

from typing import Any, cast

import pytest
from sqlalchemy import select

from atlas.db import Database
from atlas.models import AuditLog, ConceptMastery, QuizAttempt, QuizProgress
from tests.test_drafting import publish_source
from tests.test_mcp import error_payload, issue_token, mcp_session
from tests.test_quizzes import quiz_body

RECURSIVE_SUM = (
    "def recursive_sum(n: int) -> int:\n"
    "    if n == 0:\n"
    "        return 0\n"
    "    return n + recursive_sum(n - 1)\n"
)
FIBONACCI = (
    "def fibonacci(n: int) -> int:\n"
    "    if n <= 1:\n"
    "        return n\n"
    "    return fibonacci(n - 1) + fibonacci(n - 2)\n"
)


async def call_tool(session: Any, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    result = await session.call_tool(name, arguments)
    assert result.is_error is False, error_payload(result)
    return cast(dict[str, Any], result.structured_content)


async def generate_quiz(
    session: Any,
    *,
    concepts: list[str],
    mode: str = "multiple_choice",
    **extra: Any,
) -> dict[str, Any]:
    arguments: dict[str, Any] = {
        "concept_ids": concepts,
        "mode": mode,
        "count": len(concepts),
        "difficulty": "medium",
    }
    arguments.update(extra)
    return await call_tool(session, "quiz_generate", arguments)


def concept_progress(payload: dict[str, Any], concept_id: str) -> dict[str, Any] | None:
    return next(
        (item for item in payload.get("concepts", []) if item["concept_id"] == concept_id),
        None,
    )


def assert_no_raw_sandbox_output(payload: dict[str, Any]) -> None:
    serialized = str(payload)
    for forbidden in (
        "ATLAS_SANDBOX_VIOLATION",
        "test_recursive_sum",
        "Traceback",
        "pytest",
        "expected 10",
    ):
        assert forbidden not in serialized


async def test_numeric_quiz_mcp_applies_tolerance_and_uses_the_shared_loop(
    app: Any,
    database: Database,
    fake_upstream: Any,
) -> None:
    concept_id = "ada.concept.recursion"
    await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body(mode="numeric")
    ada_token = await issue_token(database, "ada")
    atlas_token = await issue_token(database, "atlas")

    async with mcp_session(app, "ada", ada_token) as ada:
        generated = await generate_quiz(ada, concepts=[concept_id], mode="numeric")
        quiz = generated["quiz"]
        quiz_id = quiz["id"]
        item = quiz["items"][0]
        assert quiz["mode"] == "numeric"
        assert quiz["status"] == "approved"
        assert quiz["ai_generated"] is True
        assert item["choices"] == []
        assert item["answer_key"] == {"value": 3.14, "tolerance": 0.01}
        assert item["rationale"] == "The cited source gives this value."
        assert item["citations"][0]["quote"] == "Une fonction récursive s'appelle elle-même."

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        safe = await call_tool(atlas, "quiz_get", {"quiz_id": quiz_id})
        safe_item = safe["quiz"]["items"][0]
        assert safe["quiz"]["mode"] == "numeric"
        assert safe_item["answer_key"] == {}
        assert safe_item["rationale"] == ""
        assert safe_item["prompt"]

        saved = await call_tool(
            atlas,
            "quiz_progress_save",
            {
                "quiz_id": quiz_id,
                "current_item_id": item["id"],
                "answers": [{"item_id": item["id"], "value": "3.145"}],
            },
        )
        assert saved["progress"]["current_item_id"] == item["id"]
        assert saved["progress"]["answers"] == [
            {"item_id": item["id"], "choice_id": None, "value": "3.145"}
        ]
        assert saved["quiz"]["items"][0]["answer_key"] == {}
        assert saved["quiz"]["items"][0]["rationale"] == ""
        history = await call_tool(atlas, "quiz_attempts", {"quiz_id": quiz_id})
        assert history["items"] == []

    # A fresh session resumes the persisted numeric answer without grading.
    async with mcp_session(app, "atlas", atlas_token) as atlas:
        resumed = await call_tool(atlas, "quiz_progress_get", {"quiz_id": quiz_id})
        assert resumed["progress"]["answers"][0]["value"] == "3.145"
        assert resumed["quiz"]["items"][0]["answer_key"] == {}
        ungraded = await call_tool(atlas, "quiz_attempts", {"quiz_id": quiz_id})
        assert ungraded["items"] == []

    async with database.session() as db:
        assert list(await db.scalars(select(QuizAttempt))) == []
        assert list(await db.scalars(select(ConceptMastery))) == []

    async with mcp_session(app, "ada", ada_token) as ada:
        graded = await call_tool(
            ada,
            "quiz_grade",
            {
                "quiz_id": quiz_id,
                "answers": [{"item_id": item["id"], "value": "3.145"}],
                "duration_seconds": 18,
            },
        )
        attempt = graded["attempt"]
        assert attempt["mode"] == "numeric"
        assert attempt["score"] == 1.0
        assert attempt["correct_count"] == 1
        assert attempt["item_count"] == 1
        answer = attempt["answers"][0]
        assert answer["response"] == {"value": 3.145, "raw": "3.145"}
        assert answer["answer_key"] == {"value": 3.14, "tolerance": 0.01}
        assert answer["is_correct"] is True
        assert answer["score"] == 1.0
        assert answer["rationale"] == "The cited source gives this value."
        assert answer["citations"][0]["quote"] == "Une fonction récursive s'appelle elle-même."
        assert answer["mastery_delta"][0]["concept_id"] == concept_id
        assert answer["mastery_delta"][0]["delta"] > 0

        # Tolerance is applied as an absolute bound, not a rounded comparison.
        fake_upstream.quiz_content = quiz_body(mode="numeric")
        outside = await generate_quiz(ada, concepts=[concept_id], mode="numeric")
        outside_quiz = outside["quiz"]
        outside_item = outside_quiz["items"][0]
        outside_graded = await call_tool(
            ada,
            "quiz_grade",
            {
                "quiz_id": outside_quiz["id"],
                "answers": [{"item_id": outside_item["id"], "value": "3.16"}],
                "duration_seconds": 7,
            },
        )
        outside_answer = outside_graded["attempt"]["answers"][0]
        assert outside_answer["is_correct"] is False
        assert outside_answer["score"] == 0.0
        assert outside_answer["mastery_delta"][0]["delta"] < 0

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        detail = await call_tool(atlas, "quiz_attempts", {"attempt_id": attempt["id"]})
        assert detail["attempt"]["mode"] == "numeric"
        assert detail["attempt"]["answers"][0]["answer_key"]["tolerance"] == 0.01
        cleared = await call_tool(atlas, "quiz_progress_get", {"quiz_id": quiz_id})
        assert cleared["progress"] is None
        progress = await call_tool(atlas, "progress_get", {"course": "ada"})
        concept = concept_progress(progress, concept_id)
        assert concept is not None
        assert concept["attempt_count"] == 2

    async with database.session() as db:
        attempts = list(await db.scalars(select(QuizAttempt)))
        assert len(attempts) == 2
        assert list(await db.scalars(select(QuizProgress))) == []


async def test_short_answer_mcp_grades_through_rubric_and_judge_with_mastery(
    app: Any,
    database: Database,
    fake_upstream: Any,
) -> None:
    concept_id = "ada.concept.recursion"
    await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body(mode="short_answer")
    ada_token = await issue_token(database, "ada")
    atlas_token = await issue_token(database, "atlas")

    async with mcp_session(app, "ada", ada_token) as ada:
        generated = await generate_quiz(ada, concepts=[concept_id], mode="short_answer")
        quiz = generated["quiz"]
        quiz_id = quiz["id"]
        item = quiz["items"][0]
        assert quiz["mode"] == "short_answer"
        assert item["choices"] == []
        assert item["answer_key"]["reference_answer"] == (
            "A recursive function calls itself until it reaches a base case."
        )
        assert [entry["id"] for entry in item["answer_key"]["rubric"]] == ["C1", "C2"]

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        safe = await call_tool(atlas, "quiz_get", {"quiz_id": quiz_id})
        safe_item = safe["quiz"]["items"][0]
        assert safe_item["answer_key"] == {}
        assert safe_item["rationale"] == ""
        saved = await call_tool(
            atlas,
            "quiz_progress_save",
            {
                "quiz_id": quiz_id,
                "current_item_id": item["id"],
                "answers": [
                    {
                        "item_id": item["id"],
                        "value": "A recursive function calls itself until it reaches a base case.",
                    }
                ],
            },
        )
        assert saved["progress"]["answers"][0]["value"].startswith("A recursive function")
        history = await call_tool(atlas, "quiz_attempts", {"quiz_id": quiz_id})
        assert history["items"] == []

    async with database.session() as db:
        assert list(await db.scalars(select(QuizAttempt))) == []
        assert list(await db.scalars(select(ConceptMastery))) == []

    async with mcp_session(app, "ada", ada_token) as ada:
        graded = await call_tool(
            ada,
            "quiz_grade",
            {
                "quiz_id": quiz_id,
                "answers": [
                    {
                        "item_id": item["id"],
                        "value": "A recursive function calls itself until it reaches a base case.",
                    }
                ],
                "duration_seconds": 24,
            },
        )
        attempt = graded["attempt"]
        assert attempt["mode"] == "short_answer"
        assert attempt["score"] == 1.0
        answer = attempt["answers"][0]
        assert answer["response"] == {
            "value": "A recursive function calls itself until it reaches a base case."
        }
        assert answer["answer_key"]["reference_answer"]
        assert len(answer["answer_key"]["rubric"]) == 2
        judge = answer["judge"]
        assert judge["high_confidence"] is True
        assert judge["review_status"] == "not_required"
        assert judge["confidence"] == 0.95
        assert judge["feedback"] == "The answer is clear and complete."
        assert [criterion["criterion_id"] for criterion in judge["criteria"]] == ["C1", "C2"]
        assert judge["criteria"][0]["citations"][0]["quote"] == (
            "Une fonction récursive s'appelle elle-même."
        )
        assert answer["mastery_delta"][0]["concept_id"] == concept_id
        assert answer["mastery_delta"][0]["delta"] > 0
        assert fake_upstream.judge_requests

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        queue = await call_tool(
            atlas,
            "review_status",
            {"kind": "short_answer_grade", "status": "pending"},
        )
        assert queue["items"] == []
        progress = await call_tool(atlas, "progress_get", {"course": "ada"})
        concept = concept_progress(progress, concept_id)
        assert concept is not None
        assert concept["attempt_count"] == 1
        assert concept["mastery"] > 0.5


async def test_low_confidence_short_answer_waits_for_atlas_approval_without_mastery(
    app: Any,
    database: Database,
    fake_upstream: Any,
) -> None:
    concept_id = "ada.concept.recursion"
    await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body(mode="short_answer")
    fake_upstream.judge_mode = "low"
    ada_token = await issue_token(database, "ada")
    atlas_token = await issue_token(database, "atlas")

    async with mcp_session(app, "ada", ada_token) as ada:
        generated = await generate_quiz(ada, concepts=[concept_id], mode="short_answer")
        quiz = generated["quiz"]
        quiz_id = quiz["id"]
        item = quiz["items"][0]

        graded = await call_tool(
            ada,
            "quiz_grade",
            {
                "quiz_id": quiz_id,
                "answers": [{"item_id": item["id"], "value": "It calls itself."}],
                "duration_seconds": 11,
            },
        )
        attempt = graded["attempt"]
        answer = attempt["answers"][0]
        assert attempt["score"] == 0.4
        assert answer["is_correct"] is False
        assert answer["score"] == 0.4
        assert answer["mastery_delta"] == []
        judge = answer["judge"]
        assert judge["high_confidence"] is False
        assert judge["review_status"] == "pending"
        assert judge["confidence"] == 0.2
        review_item_id = judge["review_item_id"]
        assert review_item_id

    async with database.session() as db:
        assert list(await db.scalars(select(ConceptMastery))) == []

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        progress = await call_tool(atlas, "progress_get", {"course": "ada"})
        assert concept_progress(progress, concept_id) is None
        mastery = await call_tool(atlas, "mastery_get", {})
        assert concept_progress(mastery, concept_id) is None

        detail = await call_tool(atlas, "quiz_attempts", {"attempt_id": attempt["id"]})
        pending_answer = detail["attempt"]["answers"][0]
        assert pending_answer["judge"]["review_status"] == "pending"
        assert pending_answer["mastery_delta"] == []

        queue = await call_tool(
            atlas,
            "review_status",
            {"kind": "short_answer_grade", "status": "pending"},
        )
        assert [entry["id"] for entry in queue["items"]] == [review_item_id]
        review = await call_tool(
            atlas,
            "review_status",
            {"review_item_id": review_item_id},
        )
        review_item = review["items"][0]
        assert review_item["kind"] == "short_answer_grade"
        assert review_item["status"] == "pending"
        assert review_item["tier"] == "normal"
        assert review_item["approvals_url"].endswith("/system/approvals")
        proposal = review_item["proposal"]
        assert proposal["attempt_id"] == attempt["id"]
        assert proposal["item_id"] == item["id"]
        assert proposal["answer"] == "It calls itself."
        assert proposal["reference_answer"]
        assert len(proposal["rubric"]) == 2
        assert proposal["confidence"] == 0.2
        assert proposal["feedback"] == "The answer is incomplete and needs more detail."
        assert len(proposal["criteria"]) == 2
        assert proposal["citations"][0]["quote"] == ("Une fonction récursive s'appelle elle-même.")
        assert review_item["proposed"]["answer"] == "It calls itself."

        decided = await call_tool(
            atlas,
            "review_decide",
            {
                "review_item_id": review_item_id,
                "decision": "approved",
                "reason": "The partial credit is fair.",
            },
        )
        assert decided["decision"] == "approved"
        assert decided["review_item"]["status"] == "approved"
        assert decided["review_item"]["proposal"]["answer"] == "It calls itself."

        updated = await call_tool(atlas, "quiz_attempts", {"attempt_id": attempt["id"]})
        reviewed = updated["attempt"]["answers"][0]["judge"]
        assert reviewed["review_status"] == "approved"
        assert reviewed["mastery_applied"] is True
        assert reviewed["reviewed_by"] == "atlas"

        after = await call_tool(atlas, "progress_get", {"course": "ada"})
        concept = concept_progress(after, concept_id)
        assert concept is not None
        assert concept["attempt_count"] == 1
        assert concept["mastery"] < 0.5

    async with database.session() as db:
        attempts = list(await db.scalars(select(QuizAttempt)))
        assert len(attempts) == 1
        assert str(attempts[0].id) == attempt["id"]
        masteries = list(await db.scalars(select(ConceptMastery)))
        assert [row.concept_id for row in masteries] == [concept_id]
        audits = list(
            await db.scalars(
                select(AuditLog).where(
                    AuditLog.action.in_(["review.approved", "mcp.review_decide"])
                )
            )
        )
        assert {row.action for row in audits} == {"review.approved", "mcp.review_decide"}


async def test_rejected_low_confidence_short_answer_leaves_mastery_untouched(
    app: Any,
    database: Database,
    fake_upstream: Any,
) -> None:
    concept_id = "ada.concept.recursion"
    await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body(mode="short_answer")
    fake_upstream.judge_mode = "low"
    ada_token = await issue_token(database, "ada")
    atlas_token = await issue_token(database, "atlas")

    async with mcp_session(app, "ada", ada_token) as ada:
        generated = await generate_quiz(ada, concepts=[concept_id], mode="short_answer")
        quiz = generated["quiz"]
        item = quiz["items"][0]
        graded = await call_tool(
            ada,
            "quiz_grade",
            {
                "quiz_id": quiz["id"],
                "answers": [{"item_id": item["id"], "value": "It calls itself."}],
                "duration_seconds": 5,
            },
        )
        attempt = graded["attempt"]
        review_item_id = attempt["answers"][0]["judge"]["review_item_id"]

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        decided = await call_tool(
            atlas,
            "review_decide",
            {
                "review_item_id": review_item_id,
                "decision": "rejected",
                "reason": "The answer misses the base case.",
            },
        )
        assert decided["decision"] == "rejected"
        detail = await call_tool(atlas, "quiz_attempts", {"attempt_id": attempt["id"]})
        judge = detail["attempt"]["answers"][0]["judge"]
        assert judge["review_status"] == "rejected"
        assert judge["mastery_applied"] is False
        progress = await call_tool(atlas, "progress_get", {"course": "ada"})
        assert concept_progress(progress, concept_id) is None

    async with database.session() as db:
        assert list(await db.scalars(select(ConceptMastery))) == []


async def test_code_quiz_mcp_safe_view_progress_resume_and_pass_grading(
    app: Any,
    database: Database,
    fake_upstream: Any,
    fake_sandbox: Any,
) -> None:
    ada_token = await issue_token(database, "ada")
    atlas_token = await issue_token(database, "atlas")

    async with mcp_session(app, "ada", ada_token) as ada:
        generated = await generate_quiz(
            ada,
            concepts=["ada.concept.recursion"],
            mode="code",
            count=2,
            difficulty=None,
        )
        quiz = generated["quiz"]
        quiz_id = quiz["id"]
        assert quiz["mode"] == "code"
        assert quiz["status"] == "approved"
        assert quiz["origin"] == "official"
        assert quiz["ai_generated"] is False
        assert fake_upstream.quiz_requests == []
        assert len(quiz["items"]) == 2
        first, second = quiz["items"]
        assert first["mode"] == "code"
        assert first["answer_key"]["exercise_id"] == "ada.recursive-sum"
        assert first["answer_key"]["function_name"] == "recursive_sum"
        assert "recursive_sum" in first["answer_key"]["starter_code"]
        assert second["answer_key"]["exercise_id"] == "ada.fibonacci"
        assert "Def" not in second["answer_key"]
        assert second["rationale"]

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        safe = await call_tool(atlas, "quiz_get", {"quiz_id": quiz_id})
        safe_items = safe["quiz"]["items"]
        assert [item["answer_key"] for item in safe_items] == [{}, {}]
        assert [item["rationale"] for item in safe_items] == ["", ""]
        assert safe_items[0]["starter_code"] == first["answer_key"]["starter_code"]
        assert safe_items[0]["starter_code"]
        assert safe_items[0]["mode"] == "code"

        saved = await call_tool(
            atlas,
            "quiz_progress_save",
            {
                "quiz_id": quiz_id,
                "current_item_id": first["id"],
                "answers": [{"item_id": first["id"], "value": RECURSIVE_SUM}],
            },
        )
        assert saved["progress"]["current_item_id"] == first["id"]
        assert saved["progress"]["answers"][0]["value"] == RECURSIVE_SUM
        assert saved["quiz"]["items"][0]["starter_code"] == first["answer_key"]["starter_code"]
        assert saved["quiz"]["items"][0]["answer_key"] == {}
        history = await call_tool(atlas, "quiz_attempts", {"quiz_id": quiz_id})
        assert history["items"] == []

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        resumed = await call_tool(atlas, "quiz_progress_get", {"quiz_id": quiz_id})
        assert resumed["progress"]["answers"][0]["value"] == RECURSIVE_SUM
        assert resumed["quiz"]["items"][0]["answer_key"] == {}
        assert resumed["quiz"]["items"][0]["starter_code"]
        saved = await call_tool(
            atlas,
            "quiz_progress_save",
            {
                "quiz_id": quiz_id,
                "current_item_id": second["id"],
                "answers": [{"item_id": second["id"], "value": FIBONACCI}],
            },
        )
        assert saved["progress"]["current_item_id"] == second["id"]
        assert [entry["item_id"] for entry in saved["progress"]["answers"]] == [
            first["id"],
            second["id"],
        ]
        ungraded = await call_tool(atlas, "quiz_attempts", {"quiz_id": quiz_id})
        assert ungraded["items"] == []

    async with database.session() as db:
        assert list(await db.scalars(select(QuizAttempt))) == []
        assert list(await db.scalars(select(ConceptMastery))) == []

    async with mcp_session(app, "ada", ada_token) as ada:
        graded = await call_tool(
            ada,
            "quiz_grade",
            {
                "quiz_id": quiz_id,
                "answers": [
                    {"item_id": first["id"], "value": RECURSIVE_SUM},
                    {"item_id": second["id"], "value": FIBONACCI},
                ],
                "duration_seconds": 33,
            },
        )
        attempt = graded["attempt"]
        assert attempt["mode"] == "code"
        assert attempt["score"] == 1.0
        assert attempt["correct_count"] == 2
        assert attempt["item_count"] == 2
        assert fake_sandbox.requests == [
            {"exercise_id": "ada.recursive-sum", "code": RECURSIVE_SUM},
            {"exercise_id": "ada.fibonacci", "code": FIBONACCI},
        ]
        assert [answer["is_correct"] for answer in attempt["answers"]] == [True, True]
        for answer, exercise in zip(
            attempt["answers"],
            ("ada.recursive-sum", "ada.fibonacci"),
            strict=True,
        ):
            assert answer["mode"] == "code"
            assert answer["answer_key"]["exercise_id"] == exercise
            assert answer["answer_key"]["function_name"]
            assert answer["sandbox"] == {
                "status": "passed",
                "feedback": "All 3 hidden tests passed.",
                "tests_passed": 3,
                "tests_failed": 0,
                "duration_ms": 12,
            }
            assert answer["rationale"]
            assert answer["citations"] == []
            assert answer["mastery_delta"]
            assert_no_raw_sandbox_output(answer)

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        detail = await call_tool(atlas, "quiz_attempts", {"attempt_id": attempt["id"]})
        assert detail["attempt"]["mode"] == "code"
        assert len(detail["attempt"]["answers"]) == 2
        assert_no_raw_sandbox_output(detail)
        history = await call_tool(atlas, "quiz_attempts", {"quiz_id": quiz_id})
        assert [entry["id"] for entry in history["items"]] == [attempt["id"]]
        cleared = await call_tool(atlas, "quiz_progress_get", {"quiz_id": quiz_id})
        assert cleared["progress"] is None

    async with database.session() as db:
        attempts = list(await db.scalars(select(QuizAttempt)))
        assert len(attempts) == 1
        assert attempts[0].quiz_id is not None
        assert list(await db.scalars(select(QuizProgress))) == []


@pytest.mark.parametrize(
    ("status", "feedback", "tests_passed", "tests_failed", "is_correct", "score"),
    [
        (
            "failed",
            "2 of 3 hidden tests failed. Review the requirements and try again.",
            1,
            2,
            False,
            0.0,
        ),
        (
            "timeout",
            "Your code exceeded the 5 s sandbox time limit.",
            0,
            3,
            False,
            0.0,
        ),
        (
            "violation",
            "Network access is disabled in the code sandbox.",
            0,
            3,
            False,
            0.0,
        ),
    ],
)
async def test_code_quiz_mcp_returns_sanitized_fail_timeout_and_violation(
    app: Any,
    database: Database,
    fake_sandbox: Any,
    status: str,
    feedback: str,
    tests_passed: int,
    tests_failed: int,
    is_correct: bool,
    score: float,
) -> None:
    ada_token = await issue_token(database, "ada")
    atlas_token = await issue_token(database, "atlas")
    if status == "violation":
        fake_sandbox.payload = {
            "status": status,
            "feedback": feedback,
            "tests_passed": tests_passed,
            "tests_failed": tests_failed,
            "duration_ms": 8,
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
        fake_sandbox.duration_ms = 5000 if status == "timeout" else 12

    async with mcp_session(app, "ada", ada_token) as ada:
        generated = await generate_quiz(
            ada,
            concepts=["ada.concept.recursion"],
            mode="code",
            count=1,
        )
        quiz = generated["quiz"]
        item = quiz["items"][0]
        graded = await call_tool(
            ada,
            "quiz_grade",
            {
                "quiz_id": quiz["id"],
                "answers": [{"item_id": item["id"], "value": RECURSIVE_SUM}],
                "duration_seconds": 9,
            },
        )
        attempt = graded["attempt"]

    expected_duration = 5000 if status == "timeout" else 8 if status == "violation" else 12
    answer = attempt["answers"][0]
    assert attempt["mode"] == "code"
    assert attempt["score"] == score
    assert attempt["correct_count"] == 0
    assert answer["is_correct"] is is_correct
    assert answer["score"] == score
    assert answer["sandbox"] == {
        "status": status,
        "feedback": feedback,
        "tests_passed": tests_passed,
        "tests_failed": tests_failed,
        "duration_ms": expected_duration,
    }
    assert answer["rationale"]
    assert answer["citations"] == []
    assert answer["mastery_delta"]
    assert_no_raw_sandbox_output(attempt)

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        detail = await call_tool(atlas, "quiz_attempts", {"attempt_id": attempt["id"]})
        assert detail["attempt"]["answers"][0]["sandbox"] == answer["sandbox"]
        assert_no_raw_sandbox_output(detail)


async def test_mcp_descriptions_state_prose_code_and_dry_run_contract(
    app: Any,
    database: Database,
) -> None:
    atlas_token = await issue_token(database, "atlas")

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        listed = await atlas.list_tools()
    tools = {tool.name: tool for tool in listed.tools}
    generate = tools["quiz_generate"].description.casefold()
    grade = tools["quiz_grade"].description.casefold()
    run = tools["sandbox_run"].description.casefold()
    flat_grade = " ".join(grade.split())
    flat_run = " ".join(run.split())

    for mode in ("multiple-choice", "numeric", "short-answer", "code"):
        assert mode in generate
    assert "tolerance" in generate
    assert "rubric" in generate and "judge" in generate
    assert "study sandbox" in generate
    for phrase in (
        "numeric",
        "tolerance",
        "short-answer",
        "rubric",
        "judge",
        "provisional",
        "mastery",
        "study sandbox",
        "sanitized",
        "raw test output",
        "hidden tests",
    ):
        assert phrase in grade
    assert "deterministically" not in grade
    assert "provisional" in flat_grade
    for phrase in (
        "dry-run",
        "never creates a quiz attempt",
        "never changes mastery",
        "study sandbox",
        "raw pytest output",
        "hidden tests",
    ):
        assert phrase in flat_run


async def test_prose_and_code_quiz_scope_rules_match_multiple_choice(
    app: Any,
    database: Database,
    fake_upstream: Any,
    fake_sandbox: Any,
) -> None:
    await publish_source(app, database)
    await publish_source(
        app,
        database,
        course="euler",
        title="EULER slides",
        text="Un graphe eulérien visite chaque arête exactement une fois.",
    )
    ada_token = await issue_token(database, "ada")
    euler_token = await issue_token(database, "euler")
    atlas_token = await issue_token(database, "atlas")

    async with mcp_session(app, "ada", ada_token) as ada:
        fake_upstream.quiz_content = quiz_body(mode="numeric")
        numeric = await generate_quiz(
            ada,
            concepts=["ada.concept.recursion"],
            mode="numeric",
        )
        fake_upstream.quiz_content = quiz_body(mode="short_answer")
        short = await generate_quiz(
            ada,
            concepts=["ada.concept.recursion"],
            mode="short_answer",
        )
        code = await generate_quiz(
            ada,
            concepts=["ada.concept.recursion"],
            mode="code",
            count=1,
        )

    numeric_quiz = numeric["quiz"]
    short_quiz = short["quiz"]
    code_quiz = code["quiz"]

    async with mcp_session(app, "euler", euler_token) as euler:
        for quiz in (numeric_quiz, short_quiz, code_quiz):
            foreign_get = await euler.call_tool("quiz_get", {"quiz_id": quiz["id"]})
            assert error_payload(foreign_get)["code"] == "mcp.forbidden_scope"
            foreign_progress = await euler.call_tool("quiz_progress_get", {"quiz_id": quiz["id"]})
            assert error_payload(foreign_progress)["code"] == "mcp.forbidden_scope"
            foreign_save = await euler.call_tool(
                "quiz_progress_save",
                {
                    "quiz_id": quiz["id"],
                    "current_item_id": quiz["items"][0]["id"],
                    "answers": [],
                },
            )
            assert error_payload(foreign_save)["code"] == "mcp.forbidden_scope"
        for quiz, value in (
            (numeric_quiz, "3.14"),
            (short_quiz, "It calls itself."),
            (code_quiz, RECURSIVE_SUM),
        ):
            foreign_grade = await euler.call_tool(
                "quiz_grade",
                {
                    "quiz_id": quiz["id"],
                    "answers": [
                        {
                            "item_id": quiz["items"][0]["id"],
                            "value": value,
                        }
                    ],
                    "duration_seconds": 4,
                },
            )
            assert error_payload(foreign_grade)["code"] == "mcp.forbidden_scope"
        foreign_generate = await euler.call_tool(
            "quiz_generate",
            {
                "course": "ada",
                "concept_ids": ["ada.concept.recursion"],
                "mode": "numeric",
                "count": 1,
            },
        )
        assert error_payload(foreign_generate)["code"] == "mcp.forbidden_scope"
        foreign_sandbox = await euler.call_tool(
            "sandbox_run",
            {"exercise_id": "ada.recursive-sum", "code": RECURSIVE_SUM},
        )
        assert error_payload(foreign_sandbox)["code"] == "mcp.forbidden_scope"
        assert fake_sandbox.requests == []

        # A course without registered code exercises fails closed, never
        # generating content or calling the model.
        unavailable = await euler.call_tool(
            "quiz_generate",
            {
                "concept_ids": ["euler.concept.graphs"],
                "mode": "code",
                "count": 1,
            },
        )
        unavailable_error = error_payload(unavailable)
        assert unavailable_error["code"] == "mcp.conflict"
        assert unavailable_error["details"]["course"] == "euler"
        assert unavailable_error["details"]["draft_saved"] is True

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        for quiz in (numeric_quiz, short_quiz, code_quiz):
            safe = await call_tool(atlas, "quiz_get", {"quiz_id": quiz["id"]})
            assert safe["quiz"]["items"][0]["answer_key"] == {}
            assert safe["quiz"]["items"][0]["rationale"] == ""
            saved = await call_tool(
                atlas,
                "quiz_progress_save",
                {
                    "quiz_id": quiz["id"],
                    "current_item_id": quiz["items"][0]["id"],
                    "answers": [],
                },
            )
            assert saved["progress"]["quiz_id"] == quiz["id"]
            foreign_grade = await atlas.call_tool(
                "quiz_grade",
                {
                    "quiz_id": quiz["id"],
                    "answers": [
                        {
                            "item_id": quiz["items"][0]["id"],
                            "choice_id": ("A" if quiz["mode"] == "multiple_choice" else None),
                            "value": (None if quiz["mode"] == "multiple_choice" else "3.14"),
                        }
                    ],
                    "duration_seconds": 4,
                },
            )
            assert error_payload(foreign_grade)["code"] == "mcp.forbidden_scope"
        atlas_generate = await atlas.call_tool(
            "quiz_generate",
            {
                "concept_ids": ["ada.concept.recursion"],
                "mode": "code",
                "count": 1,
            },
        )
        assert error_payload(atlas_generate)["code"] == "mcp.forbidden_scope"
        atlas_sandbox = await atlas.call_tool(
            "sandbox_run",
            {"exercise_id": "ada.recursive-sum", "code": RECURSIVE_SUM},
        )
        assert error_payload(atlas_sandbox)["code"] == "mcp.forbidden_scope"
