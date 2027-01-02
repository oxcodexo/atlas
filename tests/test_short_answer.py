from __future__ import annotations

import json

import httpx

from atlas.db import Database
from tests.test_drafting import publish_source
from tests.test_quizzes import quiz_body
from tests.test_sources import authenticate


async def create_short_answer_quiz(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
    *,
    language: str = "en",
    request_language: str | None = None,
):
    headers = await authenticate(client, login)
    await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body(mode="short_answer", language=language)
    payload = {
        "course": "ada",
        "concept_ids": ["ada.concept.recursion"],
        "mode": "short_answer",
        "count": 1,
    }
    if request_language is not None:
        payload["language"] = request_language
    response = await client.post("/api/quizzes/generate", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return headers, response.json()["quiz"]


def answer_payload(item: dict, value: str) -> dict:
    return {
        "answers": [{"item_id": item["id"], "value": value}],
        "duration_seconds": 12,
    }


def progress_concept(body: dict, concept_id: str) -> dict | None:
    return next(
        (concept for concept in body["concepts"] if concept["concept_id"] == concept_id),
        None,
    )


async def test_high_confidence_short_answer_updates_mastery_with_rubric_feedback(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers, quiz = await create_short_answer_quiz(client, login, app, database, fake_upstream)
    item = quiz["items"][0]

    assert quiz["mode"] == "short_answer"
    assert item["choices"] == []
    assert item["answer_key"]["reference_answer"] == (
        "A recursive function calls itself until it reaches a base case."
    )
    assert [criterion["id"] for criterion in item["answer_key"]["rubric"]] == [
        "C1",
        "C2",
    ]
    assert item["citations"][0]["quote"] == ("Une fonction récursive s'appelle elle-même.")

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json=answer_payload(
            item,
            "A recursive function calls itself until it reaches a base case.",
        ),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    attempt = response.json()["attempt"]

    assert attempt["mode"] == "short_answer"
    assert attempt["score"] == 1.0
    assert attempt["correct_count"] == 1
    feedback = attempt["answers"][0]
    assert feedback["mode"] == "short_answer"
    assert feedback["response"] == {
        "value": "A recursive function calls itself until it reaches a base case."
    }
    assert feedback["answer_key"]["reference_answer"]
    assert len(feedback["answer_key"]["rubric"]) == 2
    assert feedback["is_correct"] is True
    assert feedback["score"] == 1.0
    assert feedback["judge"]["high_confidence"] is True
    assert feedback["judge"]["review_status"] == "not_required"
    assert feedback["judge"]["confidence"] == 0.95
    assert feedback["judge"]["feedback"] == "The answer is clear and complete."
    assert [criterion["criterion_id"] for criterion in feedback["judge"]["criteria"]] == [
        "C1",
        "C2",
    ]
    criterion = feedback["judge"]["criteria"][0]
    assert criterion["points"] == 1.0
    assert criterion["feedback"] == "The criterion is clearly met."
    assert criterion["citations"][0]["quote"] == ("Une fonction récursive s'appelle elle-même.")

    assert fake_upstream.judge_requests[-1]["stream"] is False
    prompt = fake_upstream.judge_requests[-1]["messages"][-1]["content"]
    assert "English" in prompt
    assert "A recursive function calls itself until it reaches a base case." in prompt
    assert "Une fonction récursive s'appelle elle-même." in prompt

    queue = (
        await client.get(
            "/api/review/items",
            params={"kind": "short_answer_grade"},
        )
    ).json()["items"]
    assert queue == []

    progress = (await client.get("/api/progress", params={"course": "ada"})).json()
    concept = progress_concept(progress, "ada.concept.recursion")
    assert concept is not None
    assert concept["attempt_count"] == 1
    assert concept["mastery"] > 0.5


async def test_low_confidence_short_answer_waits_for_review_and_does_not_update_mastery(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers, quiz = await create_short_answer_quiz(client, login, app, database, fake_upstream)
    item = quiz["items"][0]
    fake_upstream.judge_mode = "low"

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json=answer_payload(item, "It calls itself."),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    attempt = response.json()["attempt"]
    feedback = attempt["answers"][0]

    assert attempt["score"] == 0.4
    assert feedback["is_correct"] is False
    assert feedback["score"] == 0.4
    assert feedback["judge"]["high_confidence"] is False
    assert feedback["judge"]["review_status"] == "pending"
    assert feedback["judge"]["confidence"] == 0.2
    assert feedback["judge"]["review_item_id"]

    progress = (await client.get("/api/progress", params={"course": "ada"})).json()
    assert progress_concept(progress, "ada.concept.recursion") is None

    queue = (
        await client.get(
            "/api/review/items",
            params={"kind": "short_answer_grade", "status": "pending"},
        )
    ).json()["items"]
    assert len(queue) == 1
    review = queue[0]
    assert review["id"] == feedback["judge"]["review_item_id"]
    assert review["course"] == "ada"
    assert review["tier"] == "normal"
    assert review["target_id"] == f"{attempt['id']}:{item['id']}"

    detail = (await client.get(f"/api/review/items/{review['id']}", headers=headers)).json()["item"]
    proposal = detail["proposal"]
    assert proposal["attempt_id"] == attempt["id"]
    assert proposal["item_id"] == item["id"]
    assert proposal["answer"] == "It calls itself."
    assert proposal["reference_answer"]
    assert len(proposal["rubric"]) == 2
    assert proposal["confidence"] == 0.2
    assert proposal["feedback"] == "The answer is incomplete and needs more detail."
    assert len(proposal["criteria"]) == 2
    assert proposal["citations"][0]["quote"] == ("Une fonction récursive s'appelle elle-même.")

    decided = await client.post(
        f"/api/review/items/{review['id']}/decide",
        json={"decision": "approved"},
        headers=headers,
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["item"]["status"] == "approved"

    stored = (await client.get(f"/api/quizzes/{quiz['id']}/attempts", headers=headers)).json()[
        "items"
    ][0]
    reviewed = stored["answers"][0]["judge"]
    assert reviewed["review_status"] == "approved"
    assert reviewed["mastery_applied"] is True
    assert reviewed["reviewed_by"] == "student"

    progress = (await client.get("/api/progress", params={"course": "ada"})).json()
    concept = progress_concept(progress, "ada.concept.recursion")
    assert concept is not None
    assert concept["attempt_count"] == 1
    assert concept["mastery"] < 0.5


async def test_low_confidence_grade_on_an_exam_critical_quiz_uses_exam_critical_review(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database, kind="exam", title="ADA exam")
    fake_upstream.quiz_content = quiz_body(mode="short_answer")

    created = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "short_answer",
            "count": 1,
            "exam_critical": True,
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["quiz"]["tier"] == "exam-critical"
    item_review = body["review_items"][0]
    assert item_review["tier"] == "exam-critical"

    decided = await client.post(
        f"/api/review/items/{item_review['id']}/decide",
        json={"decision": "approved"},
        headers=headers,
    )
    assert decided.status_code == 200, decided.text

    fake_upstream.judge_mode = "low"
    response = await client.post(
        f"/api/quizzes/{body['quiz']['id']}/attempts",
        json=answer_payload(body["quiz"]["items"][0], "It calls itself."),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    feedback = response.json()["attempt"]["answers"][0]
    assert feedback["judge"]["review_status"] == "pending"

    queue = (
        await client.get(
            "/api/review/items",
            params={"kind": "short_answer_grade", "status": "pending"},
        )
    ).json()["items"]
    assert len(queue) == 1
    assert queue[0]["tier"] == "exam-critical"
    assert queue[0]["id"] == feedback["judge"]["review_item_id"]


async def test_rejecting_a_low_confidence_grade_keeps_mastery_untouched(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers, quiz = await create_short_answer_quiz(client, login, app, database, fake_upstream)
    item = quiz["items"][0]
    fake_upstream.judge_mode = "low"

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json=answer_payload(item, "It calls itself."),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    feedback = response.json()["attempt"]["answers"][0]
    review_id = feedback["judge"]["review_item_id"]

    decided = await client.post(
        f"/api/review/items/{review_id}/decide",
        json={"decision": "rejected", "reason": "The answer misses the base case."},
        headers=headers,
    )
    assert decided.status_code == 200, decided.text

    progress = (await client.get("/api/progress", params={"course": "ada"})).json()
    assert progress_concept(progress, "ada.concept.recursion") is None

    stored = (await client.get(f"/api/quizzes/{quiz['id']}/attempts", headers=headers)).json()[
        "items"
    ][0]
    reviewed = stored["answers"][0]["judge"]
    assert reviewed["review_status"] == "rejected"
    assert reviewed["mastery_applied"] is False


async def test_short_answer_validation_rejects_a_missing_rubric(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    payload = json.loads(quiz_body(mode="short_answer"))
    payload["items"][0].pop("rubric")
    fake_upstream.quiz_content = json.dumps(payload)

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "short_answer",
            "count": 1,
        },
        headers=headers,
    )
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "quiz.validation_failed"
    assert error["details"]["attempts"] == 3
    assert any(
        issue["code"] == "quiz.validation.missing_rubric"
        for issue in error["details"]["validation_errors"]
    )
    assert fake_upstream.judge_requests == []


async def test_short_answer_validation_rejects_missing_evidence(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body(mode="short_answer", evidence_ids=[])

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "short_answer",
            "count": 1,
        },
        headers=headers,
    )
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "quiz.validation_failed"
    assert any(
        issue["code"] == "quiz.validation.missing_citations"
        for issue in error["details"]["validation_errors"]
    )


async def test_judge_feedback_uses_the_request_language_and_keeps_quotes_verbatim(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers, quiz = await create_short_answer_quiz(
        client,
        login,
        app,
        database,
        fake_upstream,
        language="fr",
        request_language="fr",
    )
    item = quiz["items"][0]
    assert quiz["language"] == "fr"
    assert quiz["language_source"] == "request"
    assert item["answer_key"]["rubric"][0]["criterion"] == "Définition de la récursion"

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json=answer_payload(
            item,
            "Une fonction récursive s'appelle elle-même jusqu'au cas de base.",
        ),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    feedback = response.json()["attempt"]["answers"][0]

    assert feedback["judge"]["language"] == "fr"
    assert feedback["judge"]["feedback"] == "La réponse est claire et complète."
    assert feedback["judge"]["criteria"][0]["feedback"] == ("Le critère est clairement respecté.")
    assert feedback["judge"]["criteria"][0]["citations"][0]["quote"] == (
        "Une fonction récursive s'appelle elle-même."
    )

    prompt = fake_upstream.judge_requests[-1]["messages"][-1]["content"]
    assert "French" in prompt
    assert "Une fonction récursive s'appelle elle-même." in prompt


async def test_judge_feedback_falls_back_to_the_account_language(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    changed = await client.patch("/api/auth/me", json={"language": "fr"}, headers=headers)
    assert changed.status_code == 200, changed.text

    # The request has no language, so generation falls back to the account language.
    fake_upstream.quiz_content = quiz_body(mode="short_answer", language="fr")
    generated = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "short_answer",
            "count": 1,
        },
        headers=headers,
    )
    assert generated.status_code == 201, generated.text
    quiz = generated.json()["quiz"]
    assert quiz["language"] == "fr"
    assert quiz["language_source"] == "ui"
    item = quiz["items"][0]

    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json=answer_payload(
            item,
            "Une fonction récursive s'appelle elle-même jusqu'au cas de base.",
        ),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    feedback = response.json()["attempt"]["answers"][0]
    assert feedback["judge"]["language"] == "fr"
    assert feedback["judge"]["feedback"] == "La réponse est claire et complète."
    prompt = fake_upstream.judge_requests[-1]["messages"][-1]["content"]
    assert "French" in prompt
