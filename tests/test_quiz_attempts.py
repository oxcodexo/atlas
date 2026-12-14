from __future__ import annotations

import httpx
import pytest
from sqlalchemy import select

from atlas.db import Database
from atlas.models import AuditLog
from tests.test_drafting import publish_source
from tests.test_quizzes import quiz_body
from tests.test_sources import authenticate


async def create_quiz(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
    *,
    mode: str = "multiple_choice",
    count: int = 1,
    concepts: list[str] | None = None,
    exam_critical: bool = False,
) -> tuple[dict[str, str], dict]:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body(concepts=concepts, mode=mode)
    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": concepts or ["ada.concept.recursion"],
            "mode": mode,
            "count": count,
            "exam_critical": exam_critical,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return headers, response.json()["quiz"]


async def test_multiple_choice_attempt_is_graded_with_feedback_and_citations(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers, quiz = await create_quiz(client, login, app, database, fake_upstream)
    item = quiz["items"][0]

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [{"item_id": item["id"], "choice_id": "A"}],
            "duration_seconds": 42,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    attempt = response.json()["attempt"]

    assert attempt["quiz_id"] == quiz["id"]
    assert attempt["course"] == "ada"
    assert attempt["mode"] == "multiple_choice"
    assert attempt["score"] == 1.0
    assert attempt["correct_count"] == 1
    assert attempt["item_count"] == 1
    assert attempt["duration_seconds"] == 42
    assert attempt["item_ids"] == [item["id"]]
    assert attempt["concept_ids"] == ["ada.concept.recursion"]
    assert attempt["ai_generated"] is True
    assert attempt["origin"] == "official"
    assert attempt["tier"] == "normal"
    assert attempt["quiz_provenance"]["model"] == "openai/gpt-4o-mini"
    assert attempt["submitted_at"]

    feedback = attempt["answers"][0]
    assert feedback["item_id"] == item["id"]
    assert feedback["position"] == 1
    assert feedback["prompt"] == item["prompt"]
    assert feedback["response"] == {"choice_id": "A", "choice_text": "A recursive call"}
    assert feedback["answer_key"]["choice_id"] == "A"
    assert feedback["is_correct"] is True
    assert feedback["score"] == 1.0
    assert feedback["rationale"] == item["rationale"]
    assert feedback["concept_ids"] == ["ada.concept.recursion"]
    assert feedback["citations"][0]["quote"] == ("Une fonction récursive s'appelle elle-même.")
    assert feedback["citations"][0]["resolved"] is True

    # Grading is deterministic: the attempt made no additional model call.
    assert len(fake_upstream.quiz_requests) == 1

    listing = await client.get(
        f"/api/quizzes/{quiz['id']}/attempts",
        headers=headers,
    )
    assert listing.status_code == 200, listing.text
    stored = listing.json()["items"]
    assert len(stored) == 1
    assert stored[0]["id"] == attempt["id"]
    assert stored[0]["score"] == 1.0
    assert stored[0]["duration_seconds"] == 42
    assert stored[0]["answers"][0]["item_id"] == item["id"]

    async with database.session() as session:
        audits = list(
            await session.scalars(
                select(AuditLog).where(
                    AuditLog.action == "quiz.attempt",
                    AuditLog.target_id == quiz["id"],
                )
            )
        )
    assert len(audits) == 1
    assert audits[0].actor == "student"
    assert audits[0].details["score"] == 1.0
    assert audits[0].details["attempt_id"] == attempt["id"]


async def test_incorrect_multiple_choice_is_scored_zero_with_the_correct_answer(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers, quiz = await create_quiz(client, login, app, database, fake_upstream)
    item = quiz["items"][0]

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [{"item_id": item["id"], "choice_id": "B"}],
            "duration_seconds": 9,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    attempt = response.json()["attempt"]

    assert attempt["score"] == 0.0
    assert attempt["correct_count"] == 0
    feedback = attempt["answers"][0]
    assert feedback["is_correct"] is False
    assert feedback["score"] == 0.0
    assert feedback["response"] == {
        "choice_id": "B",
        "choice_text": "A base case",
    }
    assert feedback["answer_key"]["choice_id"] == "A"
    assert feedback["answer_key"]["choice_text"] == "A recursive call"
    assert feedback["rationale"]
    assert feedback["citations"]


async def test_numeric_answers_are_graded_deterministically_within_tolerance(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers, quiz = await create_quiz(
        client,
        login,
        app,
        database,
        fake_upstream,
        mode="numeric",
    )
    item = quiz["items"][0]
    assert quiz["items"][0]["answer_key"] == {"value": 3.14, "tolerance": 0.01}

    partial = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [{"item_id": item["id"], "value": "3.145"}],
            "duration_seconds": 15,
        },
        headers=headers,
    )
    assert partial.status_code == 201, partial.text
    attempt = partial.json()["attempt"]
    assert attempt["score"] == 1.0
    feedback = attempt["answers"][0]
    assert feedback["is_correct"] is True
    assert feedback["response"] == {"value": 3.145, "raw": "3.145"}
    assert feedback["answer_key"] == {
        "value": 3.14,
        "tolerance": 0.01,
    }

    outside = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [{"item_id": item["id"], "value": "3.16"}],
            "duration_seconds": 5,
        },
        headers=headers,
    )
    assert outside.status_code == 201, outside.text
    assert outside.json()["attempt"]["score"] == 0.0
    assert outside.json()["attempt"]["answers"][0]["is_correct"] is False


async def test_approved_quiz_detail_hides_answers_until_an_attempt_is_graded(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers, quiz = await create_quiz(client, login, app, database, fake_upstream)
    item = quiz["items"][0]

    detail = await client.get(f"/api/quizzes/{quiz['id']}", headers=headers)
    assert detail.status_code == 200, detail.text
    hidden = detail.json()["quiz"]["items"][0]
    assert hidden["answer_key"] == {}
    assert hidden["rationale"] == ""

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [{"item_id": item["id"], "choice_id": "A"}],
            "duration_seconds": 5,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    feedback = response.json()["attempt"]["answers"][0]
    assert feedback["answer_key"]["choice_id"] == "A"
    assert feedback["rationale"]


async def test_pending_review_quiz_keeps_answers_for_reviewers(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers, quiz = await create_quiz(
        client,
        login,
        app,
        database,
        fake_upstream,
        exam_critical=True,
    )
    assert quiz["status"] == "pending_review"

    detail = await client.get(f"/api/quizzes/{quiz['id']}", headers=headers)
    assert detail.status_code == 200, detail.text
    saved = detail.json()["quiz"]
    assert saved["items"][0]["answer_key"] == {"choice_id": "A"}
    assert saved["items"][0]["rationale"]


async def test_numeric_answers_accept_a_decimal_comma(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers, quiz = await create_quiz(
        client,
        login,
        app,
        database,
        fake_upstream,
        mode="numeric",
    )
    item = quiz["items"][0]

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [{"item_id": item["id"], "value": "3,14"}],
            "duration_seconds": 7,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    attempt = response.json()["attempt"]
    assert attempt["score"] == 1.0
    assert attempt["answers"][0]["response"] == {"value": 3.14, "raw": "3,14"}


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        ({"choice_id": "Z"}, "quiz.attempt_invalid_choice"),
        ({"value": "3.14"}, "quiz.attempt_invalid_answer"),
        ({"choice_id": None}, "quiz.attempt_invalid_answer"),
    ],
)
async def test_invalid_multiple_choice_submissions_are_rejected_without_an_attempt(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
    answer: dict,
    code: str,
) -> None:
    headers, quiz = await create_quiz(client, login, app, database, fake_upstream)
    item = quiz["items"][0]

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [{"item_id": item["id"], **answer}],
            "duration_seconds": 5,
        },
        headers=headers,
    )
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == code

    listing = await client.get(
        f"/api/quizzes/{quiz['id']}/attempts",
        headers=headers,
    )
    assert listing.json()["items"] == []


async def test_invalid_numeric_and_incomplete_submissions_are_rejected(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers, quiz = await create_quiz(
        client,
        login,
        app,
        database,
        fake_upstream,
        mode="numeric",
    )
    item = quiz["items"][0]

    non_numeric = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [{"item_id": item["id"], "value": "not a number"}],
            "duration_seconds": 5,
        },
        headers=headers,
    )
    assert non_numeric.status_code == 422, non_numeric.text
    assert non_numeric.json()["error"]["code"] == "quiz.attempt_invalid_number"

    missing = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={"answers": [], "duration_seconds": 5},
        headers=headers,
    )
    assert missing.status_code == 422, missing.text
    assert missing.json()["error"]["code"] == "quiz.attempt_incomplete"

    duplicate = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [
                {"item_id": item["id"], "value": "3.14"},
                {"item_id": item["id"], "value": "3.14"},
            ],
            "duration_seconds": 5,
        },
        headers=headers,
    )
    assert duplicate.status_code == 422, duplicate.text
    assert duplicate.json()["error"]["code"] == "quiz.attempt_duplicate_item"

    unknown = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [{"item_id": "00000000-0000-0000-0000-000000000000", "value": "3.14"}],
            "duration_seconds": 5,
        },
        headers=headers,
    )
    assert unknown.status_code == 422, unknown.text
    assert unknown.json()["error"]["code"] == "quiz.attempt_unknown_item"

    negative_duration = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [{"item_id": item["id"], "value": "3.14"}],
            "duration_seconds": -1,
        },
        headers=headers,
    )
    assert negative_duration.status_code == 422, negative_duration.text
    assert negative_duration.json()["error"]["code"] == "quiz.attempt_invalid_duration"


async def test_missing_answers_are_reported_as_incomplete(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    concepts = ["ada.concept.recursion", "ada.concept.base-case"]
    headers, quiz = await create_quiz(
        client,
        login,
        app,
        database,
        fake_upstream,
        count=2,
        concepts=concepts,
    )
    assert quiz["item_count"] == 2

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [
                {"item_id": quiz["items"][0]["id"], "choice_id": "A"},
            ],
            "duration_seconds": 5,
        },
        headers=headers,
    )
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "quiz.attempt_incomplete"
    assert error["details"]["missing_item_ids"] == [quiz["items"][1]["id"]]


async def test_multiple_attempts_are_timestamped_and_listed_newest_first(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers, quiz = await create_quiz(client, login, app, database, fake_upstream)
    item = quiz["items"][0]

    first = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [{"item_id": item["id"], "choice_id": "B"}],
            "duration_seconds": 12,
        },
        headers=headers,
    )
    assert first.status_code == 201, first.text
    second = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [{"item_id": item["id"], "choice_id": "A"}],
            "duration_seconds": 34,
        },
        headers=headers,
    )
    assert second.status_code == 201, second.text

    listing = await client.get(
        f"/api/quizzes/{quiz['id']}/attempts",
        headers=headers,
    )
    assert listing.status_code == 200, listing.text
    items = listing.json()["items"]
    assert len(items) == 2
    assert items[0]["id"] == second.json()["attempt"]["id"]
    assert items[1]["id"] == first.json()["attempt"]["id"]
    assert items[0]["submitted_at"] >= items[1]["submitted_at"]
    assert [item["score"] for item in items] == [1.0, 0.0]
    assert [item["duration_seconds"] for item in items] == [34, 12]


async def test_a_quiz_under_review_cannot_be_attempted(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers, quiz = await create_quiz(
        client,
        login,
        app,
        database,
        fake_upstream,
        exam_critical=True,
    )
    assert quiz["status"] == "pending_review"
    item = quiz["items"][0]

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [{"item_id": item["id"], "choice_id": "A"}],
            "duration_seconds": 5,
        },
        headers=headers,
    )
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "quiz.not_ready"
