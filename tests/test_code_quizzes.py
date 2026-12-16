from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from atlas.db import Database
from atlas.models import QuizItem
from atlas.quizzes import QuizError, QuizService, SubmittedAnswer
from tests.test_sources import authenticate


async def create_code_quiz(
    client: httpx.AsyncClient,
    login,
    *,
    concepts: list[str] | None = None,
    count: int = 2,
    difficulty: str | None = None,
    exam_critical: bool = False,
    language: str | None = None,
) -> tuple[dict[str, str], dict[str, Any]]:
    headers = await authenticate(client, login)
    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": concepts or ["ada.concept.recursion"],
            "mode": "code",
            "count": count,
            "difficulty": difficulty,
            "exam_critical": exam_critical,
            "language": language,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return headers, response.json()["quiz"]


async def test_code_quiz_generation_uses_registered_exercises_without_a_model_call(
    client: httpx.AsyncClient,
    login,
    fake_upstream,
) -> None:
    headers, quiz = await create_code_quiz(client, login)

    assert quiz["mode"] == "code"
    assert quiz["status"] == "approved"
    assert quiz["ai_generated"] is False
    assert quiz["provenance"]["model"] is None
    assert len(quiz["items"]) == 2
    assert fake_upstream.quiz_requests == []

    first = quiz["items"][0]
    assert first["mode"] == "code"
    assert first["answer_key"]["exercise_id"] == "ada.recursive-sum"
    assert first["answer_key"]["function_name"] == "recursive_sum"
    assert "recursive_sum" in first["starter_code"]
    assert first["concept_ids"]

    detail = await client.get(f"/api/quizzes/{quiz['id']}", headers=headers)
    assert detail.status_code == 200, detail.text
    saved = detail.json()["quiz"]
    assert saved["items"][0]["answer_key"] == {}
    assert saved["items"][0]["starter_code"] == first["starter_code"]
    assert saved["items"][0]["rationale"] == ""
    assert saved["items"][0]["citations"] == []


async def test_code_quiz_uses_the_requested_language_for_prompts_and_rationale(
    client: httpx.AsyncClient,
    login,
) -> None:
    _headers, quiz = await create_code_quiz(
        client,
        login,
        count=1,
        language="fr",
    )

    item = quiz["items"][0]
    assert quiz["language"] == "fr"
    assert item["prompt"].startswith("Implémentez")
    assert item["rationale"].startswith("Une somme récursive")


async def test_code_quiz_reports_only_concepts_the_selected_exercises_cover(
    client: httpx.AsyncClient,
    login,
) -> None:
    _headers, quiz = await create_code_quiz(
        client,
        login,
        concepts=["ada.concept.trees"],
        count=1,
    )

    assert "ada.concept.trees" not in quiz["concept_ids"]
    assert quiz["concept_ids"]
    assert set(quiz["concept_ids"]).issubset({"ada.concept.recursion", "ada.concept.base-case"})


async def test_pending_code_quiz_keeps_the_exercise_reference_for_reviewers(
    client: httpx.AsyncClient,
    login,
) -> None:
    headers, quiz = await create_code_quiz(
        client,
        login,
        count=1,
        exam_critical=True,
    )

    assert quiz["status"] == "pending_review"
    item = quiz["items"][0]
    assert item["answer_key"]["exercise_id"] == "ada.recursive-sum"
    assert item["answer_key"]["function_name"] == "recursive_sum"
    assert item["answer_key"]["starter_code"]

    detail = await client.get(f"/api/quizzes/{quiz['id']}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["quiz"]["items"][0]["answer_key"] == item["answer_key"]


async def test_code_quiz_for_course_without_exercises_fails_closed(
    client: httpx.AsyncClient,
    login,
) -> None:
    headers = await authenticate(client, login)
    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "codd",
            "concept_ids": ["codd.concept.sql"],
            "mode": "code",
            "count": 1,
        },
        headers=headers,
    )
    assert response.status_code == 409, response.text
    error = response.json()["error"]
    assert error["code"] == "quiz.code_exercises_unavailable"
    assert error["details"]["draft_saved"] is True
    assert error["details"]["quiz_id"]


async def test_passing_code_attempt_runs_the_registered_exercise(
    client: httpx.AsyncClient,
    login,
    fake_sandbox,
) -> None:
    headers, quiz = await create_code_quiz(client, login, count=1)
    item = quiz["items"][0]
    source = (
        "def recursive_sum(n: int) -> int:\n"
        "    if n == 0:\n"
        "        return 0\n"
        "    return n + recursive_sum(n - 1)\n"
    )

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [{"item_id": item["id"], "value": source}],
            "duration_seconds": 11,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    attempt = response.json()["attempt"]

    assert fake_sandbox.requests == [{"exercise_id": "ada.recursive-sum", "code": source}]
    assert attempt["mode"] == "code"
    assert attempt["score"] == 1.0
    assert attempt["correct_count"] == 1
    feedback = attempt["answers"][0]
    assert feedback["mode"] == "code"
    assert feedback["response"] == {"value": source}
    assert feedback["is_correct"] is True
    assert feedback["sandbox"] == {
        "status": "passed",
        "feedback": "All 3 hidden tests passed.",
        "tests_passed": 3,
        "tests_failed": 0,
        "duration_ms": 12,
    }
    assert feedback["answer_key"] == {
        "exercise_id": "ada.recursive-sum",
        "function_name": "recursive_sum",
    }

    listing = await client.get(
        f"/api/quizzes/{quiz['id']}/attempts",
        headers=headers,
    )
    assert listing.status_code == 200, listing.text
    assert listing.json()["items"][0]["answers"][0]["sandbox"]["status"] == "passed"


async def test_failing_code_attempt_returns_sanitized_feedback(
    client: httpx.AsyncClient,
    login,
    fake_sandbox,
) -> None:
    headers, quiz = await create_code_quiz(client, login, count=1)
    item = quiz["items"][0]
    fake_sandbox.status = "failed"
    fake_sandbox.feedback = "2 of 3 hidden tests failed. Review the requirements and try again."
    fake_sandbox.tests_passed = 1
    fake_sandbox.tests_failed = 2

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [
                {
                    "item_id": item["id"],
                    "value": "def recursive_sum(n):\n    return 0\n",
                }
            ],
            "duration_seconds": 3,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    attempt = response.json()["attempt"]

    assert attempt["score"] == 0.0
    feedback = attempt["answers"][0]
    assert feedback["is_correct"] is False
    assert feedback["sandbox"]["status"] == "failed"
    assert feedback["sandbox"]["tests_passed"] == 1
    assert feedback["sandbox"]["tests_failed"] == 2
    assert "hidden tests failed" in feedback["sandbox"]["feedback"]
    assert "assert" not in response.text.lower()
    assert "test_recursive_sum" not in response.text


async def test_timed_out_code_attempt_is_clear_and_scored_zero(
    client: httpx.AsyncClient,
    login,
    fake_sandbox,
) -> None:
    headers, quiz = await create_code_quiz(client, login, count=1)
    item = quiz["items"][0]
    fake_sandbox.status = "timeout"
    fake_sandbox.feedback = "Your code exceeded the 5 s sandbox time limit."
    fake_sandbox.tests_passed = 0
    fake_sandbox.tests_failed = 3

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [
                {
                    "item_id": item["id"],
                    "value": "def recursive_sum(n):\n    return recursive_sum(n)\n",
                }
            ],
            "duration_seconds": 4,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    feedback = response.json()["attempt"]["answers"][0]

    assert feedback["is_correct"] is False
    assert feedback["sandbox"]["status"] == "timeout"
    assert "time limit" in feedback["sandbox"]["feedback"]
    assert "Traceback" not in response.text
    assert "pytest" not in response.text


async def test_network_violation_is_reported_without_raw_sandbox_output(
    client: httpx.AsyncClient,
    login,
    fake_sandbox,
) -> None:
    headers, quiz = await create_code_quiz(client, login, count=1)
    item = quiz["items"][0]
    fake_sandbox.payload = {
        "status": "violation",
        "feedback": "Network access is disabled in the code sandbox.",
        "tests_passed": 0,
        "tests_failed": 3,
        "duration_ms": 8,
        "output": "ATLAS_SANDBOX_VIOLATION:network hidden test expected 10",
    }

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [
                {
                    "item_id": item["id"],
                    "value": "import socket\nsocket.create_connection(('example.com', 80))\n",
                }
            ],
            "duration_seconds": 2,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    feedback = response.json()["attempt"]["answers"][0]

    assert feedback["is_correct"] is False
    assert feedback["sandbox"] == {
        "status": "violation",
        "feedback": "Network access is disabled in the code sandbox.",
        "tests_passed": 0,
        "tests_failed": 3,
        "duration_ms": 8,
    }
    assert "ATLAS_SANDBOX_VIOLATION" not in response.text
    assert "expected 10" not in response.text


async def test_unregistered_exercise_is_rejected_by_the_runner(
    client: httpx.AsyncClient,
    login,
    fake_sandbox,
) -> None:
    headers, quiz = await create_code_quiz(client, login, count=1)
    item = quiz["items"][0]
    fake_sandbox.forbidden_ids = {"ada.recursive-sum"}

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [
                {
                    "item_id": item["id"],
                    "value": "def recursive_sum(n):\n    return 0\n",
                }
            ],
            "duration_seconds": 1,
        },
        headers=headers,
    )
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "quiz.exercise_unavailable"

    listing = await client.get(
        f"/api/quizzes/{quiz['id']}/attempts",
        headers=headers,
    )
    assert listing.json()["items"] == []


async def test_exercise_removed_from_the_registry_fails_closed(
    client: httpx.AsyncClient,
    login,
    database: Database,
    fake_sandbox,
) -> None:
    headers, quiz = await create_code_quiz(client, login, count=1)
    item = quiz["items"][0]
    async with database.session() as session:
        row = await session.get(QuizItem, uuid.UUID(item["id"]))
        assert row is not None
        row.answer_key = {
            "exercise_id": "ada.removed-exercise",
            "function_name": "removed",
            "starter_code": "raise NotImplementedError\n",
        }
        await session.commit()

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [
                {
                    "item_id": item["id"],
                    "value": "def removed():\n    return None\n",
                }
            ],
            "duration_seconds": 1,
        },
        headers=headers,
    )
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "quiz.exercise_unavailable"
    assert fake_sandbox.requests == []


async def test_code_item_without_a_reference_returns_a_code_specific_error(
    settings,
) -> None:
    service = QuizService(settings, review=None)  # type: ignore[arg-type]
    item = SimpleNamespace(
        id=uuid.uuid4(),
        position=1,
        mode="code",
        prompt="Implement recursive_sum(n).",
        difficulty="easy",
        concept_ids=[],
        answer_key={},
        rationale="",
    )

    with pytest.raises(QuizError) as raised:
        await service._grade_code(
            item,
            SubmittedAnswer(item_id=str(item.id), value="def recursive_sum(n):\n    return 0\n"),
            citations=[],
        )

    assert raised.value.code == "quiz.attempt_unusable_code_answer_key"


async def test_unreachable_runner_is_a_clear_service_error(
    client: httpx.AsyncClient,
    login,
    fake_sandbox,
) -> None:
    headers, quiz = await create_code_quiz(client, login, count=1)
    item = quiz["items"][0]
    fake_sandbox.raise_connection = True

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [
                {
                    "item_id": item["id"],
                    "value": "def recursive_sum(n):\n    return 0\n",
                }
            ],
            "duration_seconds": 1,
        },
        headers=headers,
    )
    assert response.status_code == 502, response.text
    assert response.json()["error"]["code"] == "quiz.sandbox_unreachable"
    assert "connection refused" not in response.text


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        ({"choice_id": "A"}, "quiz.attempt_invalid_answer"),
        ({"value": "   "}, "quiz.attempt_invalid_answer"),
        ({"value": "é" * 8000}, "quiz.attempt_code_too_long"),
    ],
)
async def test_invalid_code_answers_are_rejected_without_running_the_sandbox(
    client: httpx.AsyncClient,
    login,
    fake_sandbox,
    answer: dict[str, str],
    code: str,
) -> None:
    headers, quiz = await create_code_quiz(client, login, count=1)
    item = quiz["items"][0]

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [{"item_id": item["id"], **answer}],
            "duration_seconds": 1,
        },
        headers=headers,
    )
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == code
    assert fake_sandbox.requests == []


async def test_invalid_runner_payload_is_not_stored(
    client: httpx.AsyncClient,
    login,
    fake_sandbox,
) -> None:
    headers, quiz = await create_code_quiz(client, login, count=1)
    item = quiz["items"][0]
    fake_sandbox.payload = {"status": "passed", "feedback": ""}

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [
                {
                    "item_id": item["id"],
                    "value": "def recursive_sum(n):\n    return 0\n",
                }
            ],
            "duration_seconds": 1,
        },
        headers=headers,
    )
    assert response.status_code == 502, response.text
    assert response.json()["error"]["code"] == "quiz.sandbox_invalid_response"

    listing = await client.get(
        f"/api/quizzes/{quiz['id']}/attempts",
        headers=headers,
    )
    assert listing.json()["items"] == []
