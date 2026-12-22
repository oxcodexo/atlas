"""MCP quiz, grading, progress, and exam-critical review contract tests."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from sqlalchemy import select

from atlas.db import Database
from atlas.models import (
    AuditLog,
    ConceptMastery,
    Quiz,
    QuizAttempt,
    QuizProgress,
    Source,
    User,
)
from atlas.review import ReviewService
from atlas.scopes import COURSE_CODES
from tests.test_drafting import publish_source
from tests.test_mcp import (
    error_payload,
    issue_token,
    mcp_session,
    seed_source,
    seed_wiki_page,
    sync_wiki,
)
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

        atlas_get = await call_tool(atlas, "quiz_get", {"quiz_id": euler_quiz_id})
        assert atlas_get["quiz"]["id"] == euler_quiz_id
        assert atlas_get["quiz"]["course"] == "euler"
        safe_item = atlas_get["quiz"]["items"][0]
        assert safe_item["answer_key"] == {}
        assert safe_item["starter_code"] == ""
        assert safe_item["rationale"] == ""
        assert safe_item["prompt"]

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

        tutor_review = await call_tool(
            session,
            "review_status",
            {"review_item_id": review_item["id"]},
        )
        assert tutor_review["items"][0]["proposal"]["answer_key"] == {"choice_id": "A"}

    atlas_token = await issue_token(database, "atlas")
    async with mcp_session(app, "atlas", atlas_token) as atlas:
        pending = await call_tool(atlas, "quiz_get", {"quiz_id": quiz_id})
        assert pending["quiz"]["status"] == "pending_review"
        assert pending["quiz"]["items"] == []

        pending_review = await call_tool(
            atlas,
            "review_status",
            {"review_item_id": review_item["id"]},
        )
        pending_item = pending_review["items"][0]
        proposal = pending_item["proposal"]
        assert proposal["prompt"]
        assert proposal["choices"]
        assert proposal["answer_key"] == {}
        assert proposal["rationale"] == ""
        assert pending_item["proposed"]["answer_key"] == {}
        assert pending_item["proposed"]["rationale"] == ""
        serialized = json.dumps(pending_item)
        assert '"answer_key": {"choice_id": "A"}' not in serialized
        assert "The cited source describes the concept." not in serialized
        assert pending_item["approvals_url"].endswith("/system/approvals")

        listed = await call_tool(atlas, "review_status", {"kind": "quiz_item"})
        listed_item = next(item for item in listed["items"] if item["id"] == review_item["id"])
        assert listed_item["proposal"]["answer_key"] == {}
        assert listed_item["proposal"]["rationale"] == ""
        assert listed_item["proposed"]["answer_key"] == {}
        assert listed_item["proposed"]["rationale"] == ""

        decided = await call_tool(
            atlas,
            "review_decide",
            {
                "review_item_id": review_item["id"],
                "decision": "approved",
                "reason": "Evidence checked by the student.",
            },
        )
        assert decided["review_item"]["status"] == "approved"
        assert decided["review_item"]["decided_by"] == "atlas"
        assert decided["review_item"]["proposal"]["answer_key"] == {}
        assert decided["review_item"]["proposal"]["rationale"] == ""
        assert decided["review_item"]["proposed"]["answer_key"] == {}
        assert decided["review_item"]["proposed"]["rationale"] == ""

    async with mcp_session(app, "ada", token) as session:
        approved = await call_tool(session, "quiz_get", {"quiz_id": quiz_id})
        assert approved["quiz"]["status"] == "approved"
        assert approved["quiz"]["items"][0]["status"] == "approved"
        assert approved["quiz"]["items"][0]["answer_key"] == {"choice_id": "A"}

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


async def test_progress_saves_resume_without_grading_and_grades_once_with_review(
    app: Any,
    database: Database,
    fake_upstream: Any,
) -> None:
    concepts = ["ada.concept.recursion", "ada.concept.base-case"]
    await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body(concepts=concepts)
    ada_token = await issue_token(database, "ada")
    atlas_token = await issue_token(database, "atlas")

    async with mcp_session(app, "ada", ada_token) as ada:
        generated = await generate_quiz(ada, concepts=concepts)
    quiz = generated["quiz"]
    quiz_id = quiz["id"]
    items = quiz["items"]
    assert len(items) == 2
    assert quiz["status"] == "approved"

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        saved = await call_tool(
            atlas,
            "quiz_progress_save",
            {
                "quiz_id": quiz_id,
                "current_item_id": items[0]["id"],
                "answers": [{"item_id": items[0]["id"], "choice_id": "A"}],
            },
        )
        assert saved["quiz"]["id"] == quiz_id
        for item in saved["quiz"]["items"]:
            assert item["answer_key"] == {}
            assert item["starter_code"] == ""
            assert item["rationale"] == ""
        assert saved["progress"]["quiz_id"] == quiz_id
        assert saved["progress"]["course"] == "ada"
        assert saved["progress"]["quiz_title"] == quiz["title"]
        assert saved["progress"]["current_item_id"] == items[0]["id"]
        first_answer = saved["progress"]["answers"][0]
        assert first_answer["item_id"] == items[0]["id"]
        assert first_answer["choice_id"] == "A"
        assert first_answer.get("value") is None

    async with database.session() as db:
        assert list(await db.scalars(select(QuizAttempt))) == []
        assert list(await db.scalars(select(ConceptMastery))) == []
        progress_rows = list(await db.scalars(select(QuizProgress)))
        assert len(progress_rows) == 1
        assert progress_rows[0].current_item_id == items[0]["id"]

    # A fresh MCP session resumes the same persisted quiz without grading.
    async with mcp_session(app, "ada", ada_token) as ada:
        resumed = await call_tool(ada, "quiz_progress_get", {"quiz_id": quiz_id})
        assert resumed["progress"]["current_item_id"] == items[0]["id"]
        assert resumed["progress"]["answers"][0]["choice_id"] == "A"
        assert resumed["quiz"]["items"][0]["answer_key"] == {}
        assert resumed["quiz"]["items"][1]["rationale"] == ""
        listed = await call_tool(ada, "quiz_progress_get", {})
        assert [entry["quiz"]["id"] for entry in listed["in_progress"]] == [quiz_id]
        assert listed["in_progress"][0]["quiz"]["items"][0]["starter_code"] == ""
        tutor_save = await ada.call_tool(
            "quiz_progress_save",
            {
                "quiz_id": quiz_id,
                "current_item_id": items[1]["id"],
                "answers": [],
            },
        )
        assert error_payload(tutor_save)["code"] == "mcp.forbidden_scope"

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        saved_again = await call_tool(
            atlas,
            "quiz_progress_save",
            {
                "quiz_id": quiz_id,
                "current_item_id": items[1]["id"],
                "answers": [{"item_id": items[1]["id"], "choice_id": "B"}],
            },
        )
        assert saved_again["progress"]["current_item_id"] == items[1]["id"]
        assert [entry["item_id"] for entry in saved_again["progress"]["answers"]] == [
            items[0]["id"],
            items[1]["id"],
        ]
        assert [entry["choice_id"] for entry in saved_again["progress"]["answers"]] == [
            "A",
            "B",
        ]

        invalid = await atlas.call_tool(
            "quiz_progress_save",
            {
                "quiz_id": quiz_id,
                "current_item_id": items[1]["id"],
                "answers": [{"item_id": items[1]["id"], "choice_id": "Z"}],
            },
        )
        invalid_error = error_payload(invalid)
        assert invalid_error["code"] == "mcp.validation_error"
        assert invalid_error["details"]["choice_id"] == "Z"
        unchanged = await call_tool(atlas, "quiz_progress_get", {"quiz_id": quiz_id})
        assert unchanged["progress"]["current_item_id"] == items[1]["id"]
        assert unchanged["progress"]["answers"] == saved_again["progress"]["answers"]

    async with database.session() as db:
        assert list(await db.scalars(select(QuizAttempt))) == []
        assert list(await db.scalars(select(ConceptMastery))) == []

    # Grading happens once at the end through the tutor and records mastery once.
    async with mcp_session(app, "ada", ada_token) as ada:
        graded = await call_tool(
            ada,
            "quiz_grade",
            {
                "quiz_id": quiz_id,
                "answers": [
                    {"item_id": items[0]["id"], "choice_id": "A"},
                    {"item_id": items[1]["id"], "choice_id": "B"},
                ],
                "duration_seconds": 77,
            },
        )
        attempt = graded["attempt"]

    assert attempt["quiz_id"] == quiz_id
    assert attempt["course"] == "ada"
    assert attempt["score"] == pytest.approx(0.5)
    assert attempt["correct_count"] == 1
    assert attempt["item_count"] == 2
    assert attempt["duration_seconds"] == 77
    first, second = attempt["answers"]
    assert first["response"] == {"choice_id": "A", "choice_text": "A recursive call"}
    assert first["answer_key"] == {"choice_id": "A", "choice_text": "A recursive call"}
    assert first["is_correct"] is True
    assert first["rationale"] == "The cited source describes the concept."
    assert first["citations"][0]["quote"] == "Une fonction récursive s'appelle elle-même."
    first_delta = first["mastery_delta"][0]
    assert first_delta["concept_id"] == concepts[0]
    assert first_delta["before"] == pytest.approx(0.5)
    assert first_delta["after"] == pytest.approx(7 / 11)
    assert first_delta["delta"] == pytest.approx(3 / 22)

    assert second["response"] == {"choice_id": "B", "choice_text": "A base case"}
    assert second["answer_key"] == {"choice_id": "A", "choice_text": "A recursive call"}
    assert second["is_correct"] is False
    assert second["score"] == 0.0
    assert second["rationale"] == "The cited source describes the concept."
    assert second["citations"][0]["quote"] == "Une fonction récursive s'appelle elle-même."
    second_delta = second["mastery_delta"][0]
    assert second_delta["concept_id"] == concepts[1]
    assert second_delta["before"] == pytest.approx(0.5)
    assert second_delta["after"] == pytest.approx(4 / 11)
    assert second_delta["delta"] == pytest.approx(-3 / 22)

    async with database.session() as db:
        attempts = list(await db.scalars(select(QuizAttempt)))
        assert [row.id for row in attempts] == [uuid.UUID(attempt["id"])]
        assert attempts[0].quiz_id == uuid.UUID(quiz_id)
        masteries = {row.concept_id: row for row in await db.scalars(select(ConceptMastery))}
        assert set(masteries) == set(concepts)
        assert masteries[concepts[0]].alpha == pytest.approx(3.5)
        assert masteries[concepts[0]].beta == pytest.approx(2.0)
        assert masteries[concepts[1]].alpha == pytest.approx(2.0)
        assert masteries[concepts[1]].beta == pytest.approx(3.5)
        assert list(await db.scalars(select(QuizProgress))) == []

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        detail = await call_tool(atlas, "quiz_attempts", {"attempt_id": attempt["id"]})
        assert detail["attempt"]["id"] == attempt["id"]
        assert detail["attempt"]["answers"][1]["mastery_delta"][0]["delta"] == pytest.approx(
            -3 / 22
        )
        history = await call_tool(atlas, "quiz_attempts", {"course": "ada"})
        assert [item["id"] for item in history["items"]] == [attempt["id"]]
        by_quiz = await call_tool(atlas, "quiz_attempts", {"quiz_id": quiz_id})
        assert [item["id"] for item in by_quiz["items"]] == [attempt["id"]]
        cleared = await call_tool(atlas, "quiz_progress_get", {"quiz_id": quiz_id})
        assert cleared["progress"] is None
        assert cleared["quiz"]["items"][0]["answer_key"] == {}


async def test_exam_critical_progress_is_blocked_until_every_item_is_approved(
    app: Any,
    database: Database,
    fake_upstream: Any,
    settings: Any,
) -> None:
    concepts = ["ada.concept.recursion", "ada.concept.base-case"]
    await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body(concepts=concepts)
    ada_token = await issue_token(database, "ada")
    atlas_token = await issue_token(database, "atlas")

    async with mcp_session(app, "ada", ada_token) as ada:
        generated = await generate_quiz(ada, concepts=concepts, exam_critical=True)
    quiz = generated["quiz"]
    quiz_id = quiz["id"]
    review_items = generated["review_items"]
    assert quiz["status"] == "pending_review"
    assert len(review_items) == 2

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        blocked_save = await atlas.call_tool(
            "quiz_progress_save",
            {
                "quiz_id": quiz_id,
                "current_item_id": quiz["items"][0]["id"],
                "answers": [],
            },
        )
        blocked_save_error = error_payload(blocked_save)
        assert blocked_save_error["code"] == "mcp.conflict"
        assert blocked_save_error["message"] == "This quiz is not ready to take yet."
        assert blocked_save_error["details"] == {
            "quiz_id": quiz_id,
            "status": "pending_review",
        }

        blocked_get = await atlas.call_tool("quiz_progress_get", {"quiz_id": quiz_id})
        blocked_get_error = error_payload(blocked_get)
        assert blocked_get_error["code"] == "mcp.conflict"
        assert blocked_get_error["details"] == {
            "quiz_id": quiz_id,
            "status": "pending_review",
        }
        listing = await call_tool(atlas, "quiz_progress_get", {})
        assert listing["in_progress"] == []
        safe_quiz = await call_tool(atlas, "quiz_get", {"quiz_id": quiz_id})
        assert safe_quiz["quiz"]["status"] == "pending_review"
        assert safe_quiz["quiz"]["items"] == []

    async with mcp_session(app, "ada", ada_token) as ada:
        own_blocked = await ada.call_tool(
            "quiz_progress_save",
            {
                "quiz_id": quiz_id,
                "current_item_id": quiz["items"][0]["id"],
                "answers": [],
            },
        )
        assert error_payload(own_blocked)["code"] == "mcp.forbidden_scope"

    review = ReviewService(settings, app.state.wiki)
    async with database.session() as db:
        await review.decide(
            db,
            actor="student",
            item_id=uuid.UUID(review_items[0]["id"]),
            decision="approved",
            reason="First item checked.",
        )
    async with mcp_session(app, "atlas", atlas_token) as atlas:
        still_blocked = await atlas.call_tool("quiz_progress_get", {"quiz_id": quiz_id})
        assert error_payload(still_blocked)["details"]["status"] == "pending_review"
        still_blocked_save = await atlas.call_tool(
            "quiz_progress_save",
            {
                "quiz_id": quiz_id,
                "current_item_id": quiz["items"][0]["id"],
                "answers": [],
            },
        )
        assert error_payload(still_blocked_save)["code"] == "mcp.conflict"

    async with database.session() as db:
        await review.decide(
            db,
            actor="student",
            item_id=uuid.UUID(review_items[1]["id"]),
            decision="approved",
            reason="Second item checked.",
        )

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        approved = await call_tool(atlas, "quiz_get", {"quiz_id": quiz_id})
        assert approved["quiz"]["status"] == "approved"
        assert approved["quiz"]["items"][0]["answer_key"] == {}
        saved = await call_tool(
            atlas,
            "quiz_progress_save",
            {
                "quiz_id": quiz_id,
                "current_item_id": quiz["items"][0]["id"],
                "answers": [{"item_id": quiz["items"][0]["id"], "choice_id": "A"}],
            },
        )
        assert saved["quiz"]["items"][0]["answer_key"] == {}
        assert saved["quiz"]["items"][1]["rationale"] == ""
        assert saved["progress"]["current_item_id"] == quiz["items"][0]["id"]
        resumed = await call_tool(atlas, "quiz_progress_get", {"quiz_id": quiz_id})
        assert resumed["progress"]["answers"][0]["choice_id"] == "A"


async def test_quiz_attempts_and_progress_are_isolated_by_scope(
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
        ada_generated = await generate_quiz(ada, concepts=["ada.concept.recursion"])
        ada_quiz = ada_generated["quiz"]
        ada_item = ada_quiz["items"][0]
        ada_attempt = (
            await call_tool(
                ada,
                "quiz_grade",
                {
                    "quiz_id": ada_quiz["id"],
                    "answers": [{"item_id": ada_item["id"], "choice_id": "A"}],
                    "duration_seconds": 11,
                },
            )
        )["attempt"]
        forbidden_save = await ada.call_tool(
            "quiz_progress_save",
            {
                "quiz_id": ada_quiz["id"],
                "current_item_id": ada_item["id"],
                "answers": [{"item_id": ada_item["id"], "choice_id": "A"}],
            },
        )
        assert error_payload(forbidden_save)["code"] == "mcp.forbidden_scope"

    async with mcp_session(app, "euler", euler_token) as euler:
        euler_generated = await generate_quiz(euler, concepts=["euler.concept.graphs"])
        euler_quiz = euler_generated["quiz"]
        euler_item = euler_quiz["items"][0]
        euler_attempt = (
            await call_tool(
                euler,
                "quiz_grade",
                {
                    "quiz_id": euler_quiz["id"],
                    "answers": [{"item_id": euler_item["id"], "choice_id": "A"}],
                    "duration_seconds": 12,
                },
            )
        )["attempt"]
        forbidden_save = await euler.call_tool(
            "quiz_progress_save",
            {
                "quiz_id": euler_quiz["id"],
                "current_item_id": euler_item["id"],
                "answers": [{"item_id": euler_item["id"], "choice_id": "A"}],
            },
        )
        assert error_payload(forbidden_save)["code"] == "mcp.forbidden_scope"

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        await call_tool(
            atlas,
            "quiz_progress_save",
            {
                "quiz_id": ada_quiz["id"],
                "current_item_id": ada_item["id"],
                "answers": [{"item_id": ada_item["id"], "choice_id": "A"}],
            },
        )
        await call_tool(
            atlas,
            "quiz_progress_save",
            {
                "quiz_id": euler_quiz["id"],
                "current_item_id": euler_item["id"],
                "answers": [{"item_id": euler_item["id"], "choice_id": "A"}],
            },
        )

    missing_attempt_id = str(uuid.uuid4())
    async with mcp_session(app, "ada", ada_token) as ada:
        own_attempts = await call_tool(ada, "quiz_attempts", {})
        assert [item["course"] for item in own_attempts["items"]] == ["ada"]
        own_detail = await call_tool(ada, "quiz_attempts", {"attempt_id": ada_attempt["id"]})
        assert own_detail["attempt"]["course"] == "ada"

        foreign_attempt_list = await ada.call_tool("quiz_attempts", {"course": "euler"})
        assert error_payload(foreign_attempt_list)["code"] == "mcp.forbidden_scope"
        foreign_attempt_detail = await ada.call_tool(
            "quiz_attempts", {"attempt_id": euler_attempt["id"]}
        )
        foreign_detail_error = error_payload(foreign_attempt_detail)
        assert foreign_detail_error["code"] == "mcp.forbidden_scope"
        assert foreign_detail_error["details"] == {
            "scope": "ada",
            "action": "quiz_attempts",
            "course": "euler",
            "attempt_id": euler_attempt["id"],
        }
        missing_attempt = await ada.call_tool("quiz_attempts", {"attempt_id": missing_attempt_id})
        missing_attempt_error = error_payload(missing_attempt)
        assert missing_attempt_error["code"] == "mcp.not_found"
        assert missing_attempt_error["details"] == {"attempt_id": missing_attempt_id}

        own_progress = await call_tool(ada, "quiz_progress_get", {})
        assert [entry["quiz"]["course"] for entry in own_progress["in_progress"]] == ["ada"]
        assert own_progress["in_progress"][0]["quiz"]["items"][0]["answer_key"] == {}
        own_progress_detail = await call_tool(ada, "quiz_progress_get", {"quiz_id": ada_quiz["id"]})
        assert own_progress_detail["progress"]["course"] == "ada"
        assert own_progress_detail["quiz"]["items"][0]["rationale"] == ""

        foreign_progress_list = await ada.call_tool("quiz_progress_get", {"course": "euler"})
        assert error_payload(foreign_progress_list)["code"] == "mcp.forbidden_scope"
        foreign_progress_detail = await ada.call_tool(
            "quiz_progress_get", {"quiz_id": euler_quiz["id"]}
        )
        assert error_payload(foreign_progress_detail)["code"] == "mcp.forbidden_scope"
        foreign_progress_save = await ada.call_tool(
            "quiz_progress_save",
            {
                "quiz_id": euler_quiz["id"],
                "current_item_id": euler_item["id"],
                "answers": [],
            },
        )
        assert error_payload(foreign_progress_save)["code"] == "mcp.forbidden_scope"

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        all_attempts = await call_tool(atlas, "quiz_attempts", {})
        assert {item["course"] for item in all_attempts["items"]} == {"ada", "euler"}
        euler_attempts = await call_tool(atlas, "quiz_attempts", {"course": "euler"})
        assert [item["course"] for item in euler_attempts["items"]] == ["euler"]
        attempt_detail = await call_tool(
            atlas, "quiz_attempts", {"attempt_id": euler_attempt["id"]}
        )
        assert attempt_detail["attempt"]["answers"][0]["answer_key"] == {
            "choice_id": "A",
            "choice_text": "A recursive call",
        }
        mismatch = await atlas.call_tool(
            "quiz_attempts",
            {"attempt_id": euler_attempt["id"], "course": "ada"},
        )
        mismatch_error = error_payload(mismatch)
        assert mismatch_error["code"] == "mcp.validation_error"
        assert mismatch_error["details"]["attempt_id"] == euler_attempt["id"]
        assert mismatch_error["details"]["course"] == "euler"

        all_progress = await call_tool(atlas, "quiz_progress_get", {})
        assert {entry["quiz"]["course"] for entry in all_progress["in_progress"]} == {
            "ada",
            "euler",
        }
        euler_progress = await call_tool(atlas, "quiz_progress_get", {"course": "euler"})
        assert [entry["progress"]["course"] for entry in euler_progress["in_progress"]] == ["euler"]
        cross_save = await call_tool(
            atlas,
            "quiz_progress_save",
            {
                "quiz_id": euler_quiz["id"],
                "current_item_id": euler_item["id"],
                "answers": [{"item_id": euler_item["id"], "choice_id": "B"}],
            },
        )
        assert cross_save["progress"]["quiz_id"] == euler_quiz["id"]
        assert cross_save["progress"]["course"] == "euler"
        mismatch_progress = await atlas.call_tool(
            "quiz_progress_get", {"quiz_id": euler_quiz["id"], "course": "ada"}
        )
        mismatch_progress_error = error_payload(mismatch_progress)
        assert mismatch_progress_error["code"] == "mcp.validation_error"
        assert mismatch_progress_error["details"]["quiz_id"] == euler_quiz["id"]
        assert mismatch_progress_error["details"]["course"] == "euler"

    async with mcp_session(app, "euler", euler_token) as euler:
        own_attempts = await call_tool(euler, "quiz_attempts", {})
        assert [item["course"] for item in own_attempts["items"]] == ["euler"]
        foreign_attempt = await euler.call_tool("quiz_attempts", {"attempt_id": ada_attempt["id"]})
        assert error_payload(foreign_attempt)["code"] == "mcp.forbidden_scope"
        own_progress = await call_tool(euler, "quiz_progress_get", {})
        assert [entry["quiz"]["course"] for entry in own_progress["in_progress"]] == ["euler"]
        assert own_progress["in_progress"][0]["progress"]["answers"][0]["choice_id"] == "B"


async def test_attempt_history_and_detail_survive_quiz_deletion(
    app: Any,
    database: Database,
    fake_upstream: Any,
) -> None:
    concept_id = "ada.concept.recursion"
    await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body(concepts=[concept_id])
    ada_token = await issue_token(database, "ada")
    atlas_token = await issue_token(database, "atlas")

    async with mcp_session(app, "ada", ada_token) as ada:
        generated = await generate_quiz(ada, concepts=[concept_id])
        quiz = generated["quiz"]
        item = quiz["items"][0]
        attempt = (
            await call_tool(
                ada,
                "quiz_grade",
                {
                    "quiz_id": quiz["id"],
                    "answers": [{"item_id": item["id"], "choice_id": "A"}],
                    "duration_seconds": 21,
                },
            )
        )["attempt"]
    async with mcp_session(app, "atlas", atlas_token) as atlas:
        await call_tool(
            atlas,
            "quiz_progress_save",
            {
                "quiz_id": quiz["id"],
                "current_item_id": item["id"],
                "answers": [{"item_id": item["id"], "choice_id": "B"}],
            },
        )

    async with database.session() as db:
        quiz_row = await db.get(Quiz, uuid.UUID(quiz["id"]))
        assert quiz_row is not None
        await db.delete(quiz_row)
        await db.commit()

    async with database.session() as db:
        stored = await db.get(QuizAttempt, uuid.UUID(attempt["id"]))
        assert stored is not None
        assert stored.quiz_id is None
        assert stored.course == "ada"
        assert stored.quiz_title == quiz["title"]
        assert stored.tier == "normal"
        assert stored.difficulty == "medium"
        assert stored.quiz_provenance["model"] == "openai/gpt-4o-mini"
        assert list(await db.scalars(select(QuizProgress))) == []

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        detail = await call_tool(atlas, "quiz_attempts", {"attempt_id": attempt["id"]})
        snapshot = detail["attempt"]
        assert snapshot["id"] == attempt["id"]
        assert snapshot["quiz_id"] is None
        assert snapshot["course"] == "ada"
        assert snapshot["quiz_title"] == quiz["title"]
        assert snapshot["score"] == 1.0
        assert snapshot["duration_seconds"] == 21
        assert snapshot["answers"][0]["answer_key"] == {
            "choice_id": "A",
            "choice_text": "A recursive call",
        }
        assert snapshot["quiz_provenance"]["model"] == "openai/gpt-4o-mini"
        history = await call_tool(atlas, "quiz_attempts", {"course": "ada"})
        assert [entry["id"] for entry in history["items"]] == [attempt["id"]]
        by_deleted_quiz = await call_tool(atlas, "quiz_attempts", {"quiz_id": quiz["id"]})
        assert by_deleted_quiz["items"] == []

    async with mcp_session(app, "ada", ada_token) as ada:
        own = await call_tool(ada, "quiz_attempts", {"attempt_id": attempt["id"]})
        assert own["attempt"]["quiz_id"] is None
        assert own["attempt"]["course"] == "ada"


async def test_atlas_failed_quiz_view_strips_raw_model_attempts(
    app: Any,
    database: Database,
    fake_upstream: Any,
) -> None:
    concept_id = "ada.concept.recursion"
    await publish_source(app, database)
    fake_upstream.quiz_mode = "bad_answer_key"
    ada_token = await issue_token(database, "ada")
    atlas_token = await issue_token(database, "atlas")

    async with mcp_session(app, "ada", ada_token) as ada:
        failed = await ada.call_tool(
            "quiz_generate",
            {
                "concept_ids": [concept_id],
                "mode": "multiple_choice",
                "count": 1,
                "difficulty": "medium",
            },
        )
        failed_error = error_payload(failed)
        assert failed_error["code"] == "mcp.validation_error"
        quiz_id = failed_error["details"]["quiz_id"]
        tutor_detail = await call_tool(ada, "quiz_get", {"quiz_id": quiz_id})
        assert tutor_detail["quiz"]["status"] == "failed"
        assert len(tutor_detail["quiz"]["error_detail"]["raw_attempts"]) == 3

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        safe = await call_tool(atlas, "quiz_get", {"quiz_id": quiz_id})
        detail = safe["quiz"]
        assert detail["status"] == "failed"
        assert detail["items"] == []
        assert detail["error_detail"]["code"] == "quiz.validation_failed"
        assert detail["error_detail"]["attempts"] == 3
        assert detail["error_detail"]["validation_errors"]
        assert "raw_attempts" not in detail["error_detail"]


async def test_progress_and_mastery_filter_sensitive_concepts_and_audit_blocked_drilldown(
    app: Any,
    database: Database,
    fake_upstream: Any,
) -> None:
    visible = "ada.concept.recursion"
    hidden_personal = "ada.concept.private-recursion"
    hidden_evidence = "ada.concept.restricted-recursion"
    restricted_source, _ = await seed_source(
        database,
        course="ada",
        sensitivity="restricted",
        title="Restricted recursion key",
        text="Restricted recursion evidence stays local.",
    )
    await publish_source(app, database)
    seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="private-recursion",
        title="Private recursion",
        body="Local-only recursion notes.",
        sensitivity="personal",
    )
    seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="restricted-recursion",
        title="Restricted recursion",
        body="A concept backed by local-only evidence.",
        sources=[
            {
                "source_id": restricted_source,
                "page": 1,
                "quote": "Restricted recursion evidence stays local.",
                "bbox": [0.1, 0.1, 0.9, 0.2],
            }
        ],
    )
    seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="recursion",
        title="Recursion",
        body="A recursive function calls itself.",
        extra_frontmatter={"prerequisites": [hidden_personal]},
    )
    seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="private-dependent",
        title="Private dependent",
        body="A local-only dependent concept.",
        sensitivity="personal",
        extra_frontmatter={"prerequisites": [visible]},
    )
    await sync_wiki(app, database)

    token = await issue_token(database, "ada")
    async with mcp_session(app, "ada", token) as ada:
        fake_upstream.quiz_content = quiz_body(concepts=[visible])
        generated_visible = await generate_quiz(ada, concepts=[visible])
        visible_item = generated_visible["quiz"]["items"][0]
        visible_attempt = (
            await call_tool(
                ada,
                "quiz_grade",
                {
                    "quiz_id": generated_visible["quiz"]["id"],
                    "answers": [{"item_id": visible_item["id"], "choice_id": "A"}],
                    "duration_seconds": 10,
                },
            )
        )["attempt"]
        hidden_attempt_ids: list[str] = []
        for hidden in (hidden_personal, hidden_evidence):
            fake_upstream.quiz_content = quiz_body(concepts=[hidden])
            generated = await generate_quiz(ada, concepts=[hidden])
            item = generated["quiz"]["items"][0]
            graded = await call_tool(
                ada,
                "quiz_grade",
                {
                    "quiz_id": generated["quiz"]["id"],
                    "answers": [{"item_id": item["id"], "choice_id": "A"}],
                    "duration_seconds": 10,
                },
            )
            hidden_attempt_ids.append(graded["attempt"]["id"])

    atlas_token = await issue_token(database, "atlas")
    async with mcp_session(app, "atlas", atlas_token) as atlas:
        overview = await call_tool(atlas, "progress_get", {})
        assert [item["concept_id"] for item in overview["concepts"]] == [visible]
        assert overview["weak_concepts"] == []
        assert overview["suggested_next"]["concept_id"] == visible
        assert [item["id"] for item in overview["recent_attempts"]] == [visible_attempt["id"]]
        assert overview["last_updated_at"] == visible_attempt["submitted_at"]

        mastery_list = await call_tool(atlas, "mastery_get", {})
        assert [item["concept_id"] for item in mastery_list["concepts"]] == [visible]

        detail = await call_tool(atlas, "mastery_get", {"concept_id": visible})
        concept = detail["concept"]
        assert concept["confidence"] > 0
        assert concept["prerequisites"] == []
        assert concept["prerequisite_of"] == []
        assert [item["id"] for item in concept["supporting_attempts"]] == [visible_attempt["id"]]
        assert concept["supporting_attempts"][0]["items"][0]["item_id"] == visible_item["id"]

        personal = await atlas.call_tool("mastery_get", {"concept_id": hidden_personal})
        personal_error = error_payload(personal)
        assert personal_error["code"] == "mcp.sensitivity_blocked"
        assert personal_error["details"] == {
            "boundary": "mcp",
            "sensitivity": "personal",
            "concept_id": hidden_personal,
        }

        hidden = await atlas.call_tool("mastery_get", {"concept_id": hidden_evidence})
        hidden_error = error_payload(hidden)
        assert hidden_error["code"] == "mcp.not_found"
        assert hidden_error["details"] == {"concept_id": hidden_evidence}

        attempts = await call_tool(atlas, "quiz_attempts", {})
        assert [item["id"] for item in attempts["items"]] == [visible_attempt["id"]]
        visible_attempt_detail = await call_tool(
            atlas,
            "quiz_attempts",
            {"attempt_id": visible_attempt["id"]},
        )
        assert visible_attempt_detail["attempt"]["id"] == visible_attempt["id"]
        for hidden_attempt_id in hidden_attempt_ids:
            hidden_attempt = await atlas.call_tool(
                "quiz_attempts",
                {"attempt_id": hidden_attempt_id},
            )
            hidden_attempt_error = error_payload(hidden_attempt)
            assert hidden_attempt_error["code"] == "mcp.not_found"
            assert hidden_attempt_error["details"] == {"attempt_id": hidden_attempt_id}

    async with database.session() as db:
        audit_rows = list(
            await db.scalars(
                select(AuditLog).where(
                    AuditLog.action == "sensitivity.blocked",
                    AuditLog.target_type == "concept",
                    AuditLog.target_id == hidden_personal,
                )
            )
        )
    assert len(audit_rows) == 1
    assert audit_rows[0].actor == "mcp"
    assert audit_rows[0].details == {
        "boundary": "mcp",
        "sensitivity": "personal",
        "concept_id": hidden_personal,
    }


async def test_trashed_source_citations_are_stripped_from_quiz_and_attempt_reads(
    app: Any,
    database: Database,
    fake_upstream: Any,
) -> None:
    source, _ = await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body(concepts=["ada.concept.recursion"])
    ada_token = await issue_token(database, "ada")
    atlas_token = await issue_token(database, "atlas")

    async with mcp_session(app, "ada", ada_token) as ada:
        generated = await generate_quiz(ada, concepts=["ada.concept.recursion"])
        quiz = generated["quiz"]
        quiz_id = quiz["id"]
        item = quiz["items"][0]
        assert item["citations"][0]["source_id"] == str(source.id)
        graded = await call_tool(
            ada,
            "quiz_grade",
            {
                "quiz_id": quiz_id,
                "answers": [{"item_id": item["id"], "choice_id": "A"}],
                "duration_seconds": 5,
            },
        )
        attempt = graded["attempt"]
        assert attempt["answers"][0]["citations"][0]["source_id"] == str(source.id)

    async with mcp_session(app, "atlas", atlas_token) as atlas:
        saved = await call_tool(
            atlas,
            "quiz_progress_save",
            {
                "quiz_id": quiz_id,
                "current_item_id": item["id"],
                "answers": [{"item_id": item["id"], "choice_id": "A"}],
            },
        )
        assert saved["quiz"]["items"][0]["citations"]

    async with database.session() as db:
        source_row = await db.get(Source, source.id)
        assert source_row is not None
        source_row.trashed_at = datetime.now(UTC)
        await db.commit()

    async with mcp_session(app, "ada", ada_token) as ada:
        fetched = await call_tool(ada, "quiz_get", {"quiz_id": quiz_id})
        assert fetched["quiz"]["items"][0]["citations"] == []
        assert str(source.id) not in json.dumps(fetched)

        attempt_detail = await call_tool(ada, "quiz_attempts", {"attempt_id": attempt["id"]})
        assert attempt_detail["attempt"]["answers"][0]["citations"] == []
        assert str(source.id) not in json.dumps(attempt_detail)

        resumed = await call_tool(ada, "quiz_progress_get", {"quiz_id": quiz_id})
        assert resumed["quiz"]["items"][0]["citations"] == []
        assert str(source.id) not in json.dumps(resumed)

        entries = await call_tool(ada, "quiz_progress_get", {})
        assert entries["in_progress"][0]["quiz"]["items"][0]["citations"] == []
        assert str(source.id) not in json.dumps(entries)

        progress = await call_tool(ada, "progress_get", {})
        assert str(source.id) not in json.dumps(progress)
