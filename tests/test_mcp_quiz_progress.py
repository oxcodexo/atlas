"""MCP quiz, grading, progress, and exam-critical review contract tests."""

from __future__ import annotations

import uuid
from typing import Any, cast

import pytest
from sqlalchemy import select

from atlas.db import Database
from atlas.models import AuditLog, User
from atlas.review import ReviewService
from atlas.scopes import COURSE_CODES
from tests.test_drafting import publish_source
from tests.test_mcp import error_payload, issue_token, mcp_session
from tests.test_quizzes import quiz_body


async def call_tool(session: Any, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    result = await session.call_tool(name, arguments)
    assert result.is_error is False, error_payload(result)
    return cast(dict[str, Any], result.structured_content)


async def set_ui_language(database: Database, language: str) -> None:
    async with database.session() as session:
        user = await session.scalar(select(User).order_by(User.id).limit(1))
        assert user is not None
        user.language = language
        await session.commit()


async def generate_quiz(
    session: Any,
    *,
    concepts: list[str],
    **extra: Any,
) -> dict[str, Any]:
    arguments: dict[str, Any] = {
        "concept_ids": concepts,
        "mode": "multiple_choice",
        "count": len(concepts),
        "difficulty": "medium",
    }
    arguments.update(extra)
    return await call_tool(session, "quiz_generate", arguments)


async def test_generate_fetch_grade_and_read_updated_mastery_through_mcp(
    app: Any,
    database: Database,
    fake_upstream: Any,
) -> None:
    concept_id = "ada.concept.recursion"
    await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body(concepts=[concept_id])
    token = await issue_token(database, "ada")

    async with mcp_session(app, "ada", token) as session:
        generated = await generate_quiz(session, concepts=[concept_id])

        quiz = generated["quiz"]
        quiz_id = quiz["id"]
        assert quiz["course"] == "ada"
        assert quiz["status"] == "approved"
        assert quiz["tier"] == "normal"
        assert quiz["language"] == "en"
        assert quiz["language_source"] == "ui"
        assert quiz["ai_generated"] is True
        assert quiz["item_count"] == 1
        assert generated["review_items"] == []
        item = quiz["items"][0]
        assert item["status"] == "approved"
        assert item["concept_ids"] == [concept_id]
        assert item["citations"][0]["quote"] == "Une fonction récursive s'appelle elle-même."

        fetched = await call_tool(session, "quiz_get", {"quiz_id": quiz_id})
        assert fetched["quiz"]["id"] == quiz_id
        assert fetched["quiz"]["items"][0]["answer_key"] == {"choice_id": "A"}
        assert fetched["quiz"]["items"][0]["rationale"] == "The cited source describes the concept."
        assert (
            fetched["quiz"]["items"][0]["citations"][0]["quote"]
            == "Une fonction récursive s'appelle elle-même."
        )

        graded = await call_tool(
            session,
            "quiz_grade",
            {
                "quiz_id": quiz_id,
                "answers": [{"item_id": item["id"], "choice_id": "A"}],
                "duration_seconds": 42,
            },
        )
        attempt = graded["attempt"]
        assert attempt["quiz_id"] == quiz_id
        assert attempt["course"] == "ada"
        assert attempt["score"] == 1.0
        assert attempt["correct_count"] == 1
        assert attempt["item_count"] == 1
        assert attempt["duration_seconds"] == 42
        assert attempt["created_by"] == "ada"
        assert attempt["answers"][0]["is_correct"] is True
        assert attempt["answers"][0]["answer_key"] == {
            "choice_id": "A",
            "choice_text": "A recursive call",
        }
        assert attempt["answers"][0]["citations"][0]["quote"] == (
            "Une fonction récursive s'appelle elle-même."
        )

        progress = await call_tool(session, "progress_get", {})
        assert progress["course"] == "ada"
        concept = next(item for item in progress["concepts"] if item["concept_id"] == concept_id)
        assert concept["mastery"] == pytest.approx(3.5 / 5.5)
        assert concept["band"] == "developing"
        assert concept["attempt_count"] == 1
        assert progress["weak_concepts"] == []
        assert progress["recent_attempts"][0]["id"] == attempt["id"]
        assert progress["recent_attempts"][0]["band"] == "developing"
        assert progress["suggested_next"]["concept_id"] == concept_id

        mastery = await call_tool(session, "mastery_get", {"concept_id": concept_id})
        detail = mastery["concept"]
        assert detail["concept_id"] == concept_id
        assert detail["course"] == "ada"
        assert detail["mastery"] == pytest.approx(3.5 / 5.5)
        assert detail["band"] == "developing"
        assert detail["attempt_count"] == 1
        assert detail["supporting_attempts"][0]["id"] == attempt["id"]

        listed = await call_tool(session, "mastery_get", {})
        assert listed["course"] == "ada"
        assert [item["concept_id"] for item in listed["concepts"]] == [concept_id]
        assert listed["weak_concepts"] == []

    async with database.session() as db:
        rows = list(await db.scalars(select(AuditLog).order_by(AuditLog.id)))

    generate_rows = [
        row for row in rows if row.action == "mcp.quiz_generate" and row.target_id == quiz_id
    ]
    assert len(generate_rows) == 1
    assert generate_rows[0].actor == "ada"
    assert generate_rows[0].target_type == "quiz"
    assert generate_rows[0].details["scope"] == "ada"
    assert generate_rows[0].details["course"] == "ada"
    assert generate_rows[0].details["quiz_id"] == quiz_id
    assert generate_rows[0].details["status"] == "approved"

    domain_generate = [
        row for row in rows if row.action == "quiz.generate" and row.target_id == quiz_id
    ]
    assert len(domain_generate) == 1
    assert domain_generate[0].actor == "ada"
    assert domain_generate[0].details["course"] == "ada"

    grade_rows = [
        row for row in rows if row.action == "mcp.quiz_grade" and row.target_id == quiz_id
    ]
    assert len(grade_rows) == 1
    assert grade_rows[0].actor == "ada"
    assert grade_rows[0].details == {
        "scope": "ada",
        "course": "ada",
        "quiz_id": quiz_id,
        "attempt_id": attempt["id"],
        "score": 1.0,
        "correct_count": 1,
        "item_count": 1,
    }

    domain_grade = [
        row for row in rows if row.action == "quiz.attempt" and row.target_id == quiz_id
    ]
    assert len(domain_grade) == 1
    assert domain_grade[0].actor == "ada"
    assert domain_grade[0].details["course"] == "ada"
    assert domain_grade[0].details["attempt_id"] == attempt["id"]

    quiz_tool_calls = [
        row
        for row in rows
        if row.action == "mcp.tool_call"
        and row.details.get("tool") in {"quiz_get", "quiz_grade"}
        and row.details.get("quiz_id") == quiz_id
    ]
    assert {row.details["tool"] for row in quiz_tool_calls} == {"quiz_get", "quiz_grade"}


async def test_quiz_scope_isolation_and_atlas_progress_access(
    app: Any,
    database: Database,
    fake_upstream: Any,
) -> None:
    await publish_source(app, database, course="ada", title="ADA recursion slides")
    await publish_source(
        app,
        database,
        course="euler",
        title="EULER graph slides",
        text="Un graphe eulérien visite chaque arête exactement une fois.",
    )
    fake_upstream.quiz_contents = [
        quiz_body(concepts=["ada.concept.recursion"]),
        quiz_body(concepts=["euler.concept.graphs"]),
    ]
    ada_token = await issue_token(database, "ada")
    euler_token = await issue_token(database, "euler")
    atlas_token = await issue_token(database, "atlas")

    async with mcp_session(app, "ada", ada_token) as ada:
        ada_quiz = await generate_quiz(ada, concepts=["ada.concept.recursion"])
    async with mcp_session(app, "euler", euler_token) as euler:
        euler_quiz = await generate_quiz(euler, concepts=["euler.concept.graphs"])
        euler_item = euler_quiz["quiz"]["items"][0]
        await call_tool(
            euler,
            "quiz_grade",
            {
                "quiz_id": euler_quiz["quiz"]["id"],
                "answers": [{"item_id": euler_item["id"], "choice_id": "A"}],
                "duration_seconds": 10,
            },
        )

    euler_quiz_id = euler_quiz["quiz"]["id"]
    async with mcp_session(app, "ada", ada_token) as ada:
        foreign_get = await ada.call_tool("quiz_get", {"quiz_id": euler_quiz_id})
        foreign_get_error = error_payload(foreign_get)
        assert foreign_get_error["code"] == "mcp.forbidden_scope"
        assert foreign_get_error["details"] == {
            "scope": "ada",
            "action": "quiz_get",
            "course": "euler",
            "quiz_id": euler_quiz_id,
        }

        foreign_grade = await ada.call_tool(
            "quiz_grade",
            {
                "quiz_id": euler_quiz_id,
                "answers": [{"item_id": euler_item["id"], "choice_id": "A"}],
                "duration_seconds": 10,
            },
        )
        assert error_payload(foreign_grade)["code"] == "mcp.forbidden_scope"

        foreign_generate = await ada.call_tool(
            "quiz_generate",
            {
                "course": "euler",
                "concept_ids": ["euler.concept.graphs"],
                "count": 1,
            },
        )
        assert error_payload(foreign_generate)["code"] == "mcp.forbidden_scope"

        foreign_progress = await ada.call_tool("progress_get", {"course": "euler"})
        assert error_payload(foreign_progress)["code"] == "mcp.forbidden_scope"

        foreign_mastery = await ada.call_tool("mastery_get", {"concept_id": "euler.concept.graphs"})
        assert error_payload(foreign_mastery)["code"] == "mcp.forbidden_scope"

        own_quiz = await call_tool(ada, "quiz_get", {"quiz_id": ada_quiz["quiz"]["id"]})
        assert own_quiz["quiz"]["course"] == "ada"

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        atlas_generate = await atlas.call_tool(
            "quiz_generate",
            {"concept_ids": ["ada.concept.recursion"], "count": 1},
        )
        assert error_payload(atlas_generate)["code"] == "mcp.forbidden_scope"

        atlas_get = await atlas.call_tool("quiz_get", {"quiz_id": euler_quiz_id})
        assert error_payload(atlas_get)["code"] == "mcp.forbidden_scope"

        atlas_grade = await atlas.call_tool(
            "quiz_grade",
            {
                "quiz_id": euler_quiz_id,
                "answers": [{"item_id": euler_item["id"], "choice_id": "A"}],
                "duration_seconds": 10,
            },
        )
        assert error_payload(atlas_grade)["code"] == "mcp.forbidden_scope"

        euler_progress = await call_tool(atlas, "progress_get", {"course": "euler"})
        assert euler_progress["course"] == "euler"
        euler_concept = next(
            item
            for item in euler_progress["concepts"]
            if item["concept_id"] == "euler.concept.graphs"
        )
        assert euler_concept["band"] == "developing"
        assert euler_progress["recent_attempts"][0]["course"] == "euler"

        all_progress = await call_tool(atlas, "progress_get", {})
        assert all_progress["course"] is None
        assert {item["course"] for item in all_progress["concepts"]} == {"euler"}

        euler_mastery = await call_tool(
            atlas, "mastery_get", {"concept_id": "euler.concept.graphs"}
        )
        assert euler_mastery["concept"]["course"] == "euler"
        assert euler_mastery["concept"]["band"] == "developing"


async def test_quiz_progress_and_mastery_are_isolated_across_all_six_courses(
    app: Any,
    database: Database,
    fake_upstream: Any,
) -> None:
    for course in COURSE_CODES:
        await publish_source(
            app,
            database,
            course=course,
            title=f"{course.upper()} slides",
            text=f"Le concept central du cours {course.upper()} est cité ici.",
        )
    fake_upstream.quiz_contents = [
        quiz_body(concepts=[f"{course}.concept.core"]) for course in COURSE_CODES
    ]

    quizzes: dict[str, dict[str, Any]] = {}
    for course in COURSE_CODES:
        token = await issue_token(database, course)
        async with mcp_session(app, course, token) as session:
            generated = await generate_quiz(session, concepts=[f"{course}.concept.core"])
            item = generated["quiz"]["items"][0]
            assert generated["quiz"]["course"] == course
            graded = await call_tool(
                session,
                "quiz_grade",
                {
                    "quiz_id": generated["quiz"]["id"],
                    "answers": [{"item_id": item["id"], "choice_id": "A"}],
                    "duration_seconds": 10,
                },
            )
            assert graded["attempt"]["course"] == course
            assert graded["attempt"]["score"] == 1.0
            quizzes[course] = {"quiz": generated["quiz"], "item": item}

    for caller in COURSE_CODES:
        token = await issue_token(database, caller)
        async with mcp_session(app, caller, token) as session:
            own_progress = await call_tool(session, "progress_get", {})
            assert own_progress["course"] == caller
            assert {item["course"] for item in own_progress["concepts"]} == {caller}
            assert {item["course"] for item in own_progress["recent_attempts"]} == {caller}

            own_mastery = await call_tool(session, "mastery_get", {})
            assert own_mastery["course"] == caller
            assert {item["course"] for item in own_mastery["concepts"]} == {caller}

            for other in COURSE_CODES:
                if other == caller:
                    continue
                other_quiz = quizzes[other]["quiz"]
                other_item = quizzes[other]["item"]
                other_concept = f"{other}.concept.core"

                foreign_get = await session.call_tool("quiz_get", {"quiz_id": other_quiz["id"]})
                assert error_payload(foreign_get)["code"] == "mcp.forbidden_scope"

                foreign_grade = await session.call_tool(
                    "quiz_grade",
                    {
                        "quiz_id": other_quiz["id"],
                        "answers": [{"item_id": other_item["id"], "choice_id": "A"}],
                        "duration_seconds": 10,
                    },
                )
                assert error_payload(foreign_grade)["code"] == "mcp.forbidden_scope"

                foreign_generate = await session.call_tool(
                    "quiz_generate",
                    {
                        "course": other,
                        "concept_ids": [other_concept],
                        "count": 1,
                    },
                )
                assert error_payload(foreign_generate)["code"] == "mcp.forbidden_scope"

                foreign_progress = await session.call_tool("progress_get", {"course": other})
                assert error_payload(foreign_progress)["code"] == "mcp.forbidden_scope"

                foreign_mastery = await session.call_tool(
                    "mastery_get", {"concept_id": other_concept}
                )
                assert error_payload(foreign_mastery)["code"] == "mcp.forbidden_scope"


async def test_exam_critical_quiz_is_blocked_until_every_item_is_approved(
    app: Any,
    database: Database,
    fake_upstream: Any,
    settings: Any,
) -> None:
    concept_id = "ada.concept.recursion"
    await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body(concepts=[concept_id])
    token = await issue_token(database, "ada")

    async with mcp_session(app, "ada", token) as session:
        generated = await generate_quiz(session, concepts=[concept_id], exam_critical=True)
        quiz = generated["quiz"]
        quiz_id = quiz["id"]
        assert quiz["status"] == "pending_review"
        assert quiz["tier"] == "exam-critical"
        assert quiz["items"][0]["status"] == "pending_review"
        assert len(generated["review_items"]) == 1
        review_item = generated["review_items"][0]
        assert review_item["kind"] == "quiz_item"
        assert review_item["tier"] == "exam-critical"
        assert review_item["status"] == "pending"
        assert review_item["target_id"] == quiz["items"][0]["id"]

        blocked = await session.call_tool(
            "quiz_grade",
            {
                "quiz_id": quiz_id,
                "answers": [{"item_id": quiz["items"][0]["id"], "choice_id": "A"}],
                "duration_seconds": 5,
            },
        )
        blocked_error = error_payload(blocked)
        assert blocked_error["code"] == "mcp.conflict"
        assert blocked_error["message"] == "This quiz is not ready to take yet."
        assert blocked_error["details"] == {
            "quiz_id": quiz_id,
            "status": "pending_review",
        }

    review = ReviewService(settings, app.state.wiki)
    async with database.session() as db:
        decided = await review.decide(
            db,
            actor="student",
            item_id=uuid.UUID(review_item["id"]),
            decision="approved",
            reason="Evidence checked by the student.",
        )
    assert decided["status"] == "approved"
    assert decided["decided_by"] == "student"

    async with mcp_session(app, "ada", token) as session:
        approved = await call_tool(session, "quiz_get", {"quiz_id": quiz_id})
        assert approved["quiz"]["status"] == "approved"
        assert approved["quiz"]["items"][0]["status"] == "approved"

        graded = await call_tool(
            session,
            "quiz_grade",
            {
                "quiz_id": quiz_id,
                "answers": [{"item_id": quiz["items"][0]["id"], "choice_id": "A"}],
                "duration_seconds": 5,
            },
        )
        assert graded["attempt"]["score"] == 1.0


async def test_exam_simulation_stays_pending_for_a_human_decision(
    app: Any,
    database: Database,
    settings: Any,
) -> None:
    source, _ = await publish_source(app, database)
    token = await issue_token(database, "ada")

    async with mcp_session(app, "ada", token) as session:
        submitted = await call_tool(
            session,
            "review_submit",
            {
                "kind": "exam_simulation",
                "target_id": "exam-simulation-1",
                "tier": "exam-critical",
                "title": "Recursion exam simulation",
                "proposal": {
                    "sources": [
                        {
                            "source_id": str(source.id),
                            "page": 1,
                            "quote": "Une fonction récursive s'appelle elle-même.",
                            "bbox": [0.0, 0.0, 1.0, 1.0],
                        }
                    ]
                },
            },
        )
        review_item = submitted["review_item"]
        assert review_item["kind"] == "exam_simulation"
        assert review_item["tier"] == "exam-critical"
        assert review_item["status"] == "pending"
        assert review_item["requester"] == "ada"

        listed = await call_tool(session, "review_status", {"kind": "exam_simulation"})
        assert [item["id"] for item in listed["items"]] == [review_item["id"]]
        assert listed["items"][0]["status"] == "pending"

    review = ReviewService(settings, app.state.wiki)
    async with database.session() as db:
        decided = await review.decide(
            db,
            actor="student",
            item_id=uuid.UUID(review_item["id"]),
            decision="approved",
            reason="Official evidence verified.",
        )
    assert decided["status"] == "approved"
    assert decided["decided_by"] == "student"


async def test_quiz_generate_language_falls_back_to_account_ui_language(
    app: Any,
    database: Database,
    fake_upstream: Any,
) -> None:
    concept_id = "ada.concept.recursion"
    await publish_source(app, database)
    await set_ui_language(database, "fr")
    fake_upstream.quiz_content = quiz_body(concepts=[concept_id], language="fr")
    token = await issue_token(database, "ada")

    async with mcp_session(app, "ada", token) as session:
        profile = await call_tool(session, "user_profile", {})
        assert profile["language"] == "fr"

        generated = await generate_quiz(session, concepts=[concept_id])
        quiz = generated["quiz"]
        assert quiz["language"] == "fr"
        assert quiz["language_source"] == "ui"
        assert quiz["items"][0]["prompt"] == "Donne la valeur numérique 1."
        assert (
            quiz["items"][0]["citations"][0]["quote"]
            == "Une fonction récursive s'appelle elle-même."
        )

    await set_ui_language(database, "en")
    async with mcp_session(app, "ada", token) as session:
        requested = await generate_quiz(session, concepts=[concept_id], language="fr")
        assert requested["quiz"]["language"] == "fr"
        assert requested["quiz"]["language_source"] == "request"


async def test_quiz_and_progress_errors_have_stable_structured_shapes(
    app: Any,
    database: Database,
    fake_upstream: Any,
) -> None:
    concept_id = "ada.concept.recursion"
    await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body(concepts=[concept_id])
    token = await issue_token(database, "ada")

    async with mcp_session(app, "ada", token) as session:
        malformed = await session.call_tool("quiz_get", {"quiz_id": "not-a-uuid"})
        malformed_error = error_payload(malformed)
        assert malformed_error["code"] == "mcp.validation_error"
        assert malformed_error["details"]["errors"][0]["loc"] == ["quiz_id"]

        missing = await session.call_tool("quiz_get", {"quiz_id": str(uuid.uuid4())})
        missing_error = error_payload(missing)
        assert missing_error["code"] == "mcp.not_found"
        assert missing_error["details"]["quiz_id"]

        blank = await session.call_tool(
            "quiz_generate",
            {"concept_ids": [], "count": 1},
        )
        blank_error = error_payload(blank)
        assert blank_error["code"] == "mcp.validation_error"
        assert blank_error["details"]["errors"][0]["loc"] == ["concept_ids"]

        wrong_course_concept = await session.call_tool(
            "quiz_generate",
            {"concept_ids": ["euler.concept.graphs"], "count": 1},
        )
        wrong_course_error = error_payload(wrong_course_concept)
        assert wrong_course_error["code"] == "mcp.validation_error"
        assert wrong_course_error["details"]["concept_id"] == "euler.concept.graphs"
        assert wrong_course_error["details"]["course"] == "ada"

        unknown_concept = await session.call_tool(
            "mastery_get", {"concept_id": "ada.concept.missing"}
        )
        unknown_concept_error = error_payload(unknown_concept)
        assert unknown_concept_error["code"] == "mcp.not_found"
        assert unknown_concept_error["details"] == {"concept_id": "ada.concept.missing"}

        generated = await generate_quiz(session, concepts=[concept_id])
        item = generated["quiz"]["items"][0]
        incomplete = await session.call_tool(
            "quiz_grade",
            {"quiz_id": generated["quiz"]["id"], "answers": []},
        )
        incomplete_error = error_payload(incomplete)
        assert incomplete_error["code"] == "mcp.validation_error"
        assert incomplete_error["details"]["missing_item_ids"] == [item["id"]]

        invalid_choice = await session.call_tool(
            "quiz_grade",
            {
                "quiz_id": generated["quiz"]["id"],
                "answers": [{"item_id": item["id"], "choice_id": "Z"}],
            },
        )
        invalid_choice_error = error_payload(invalid_choice)
        assert invalid_choice_error["code"] == "mcp.validation_error"
        assert invalid_choice_error["details"]["item_id"] == item["id"]
        assert invalid_choice_error["details"]["choice_id"] == "Z"
