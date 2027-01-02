from __future__ import annotations

import json

import httpx
import pytest

from atlas.db import Database
from tests.test_drafting import publish_source
from tests.test_sources import authenticate


def quiz_body(
    *,
    title: str | None = None,
    concepts: list[str] | None = None,
    evidence_ids: list[str] | None = None,
    mode: str = "multiple_choice",
    difficulty: str = "medium",
    language: str = "en",
) -> str:
    concept_ids = concepts or ["ada.concept.recursion"]
    cited = ["E1"] if evidence_ids is None else evidence_ids
    if language == "fr":
        title = title or "Récursion practice"
        prompts = (
            f"Donne la valeur numérique {index}." for index in range(1, len(concept_ids) + 1)
        )
        rationale = "La source citée donne cette valeur."
        choice_texts = ("Un appel récursif", "Un cas de base")
        rationale_choice = "La source citée décrit le concept."
    else:
        title = title or "Recursion practice"
        prompts = (f"Give numeric value {index}." for index in range(1, len(concept_ids) + 1))
        rationale = "The cited source gives this value."
        choice_texts = ("A recursive call", "A base case")
        rationale_choice = "The cited source describes the concept."
    items = []
    for concept_id in concept_ids:
        prompt = next(prompts)
        if mode == "numeric":
            items.append(
                {
                    "prompt": prompt,
                    "choices": [],
                    "answer": "3.14",
                    "tolerance": 0.01,
                    "rationale": rationale,
                    "difficulty": difficulty,
                    "concept_ids": [concept_id],
                    "evidence_ids": cited,
                }
            )
            continue
        if mode == "short_answer":
            items.append(
                {
                    "prompt": prompt,
                    "choices": [],
                    "answer": (
                        "Une fonction récursive s'appelle elle-même jusqu'au cas de base."
                        if language == "fr"
                        else "A recursive function calls itself until it reaches a base case."
                    ),
                    "tolerance": 0,
                    "rationale": rationale,
                    "difficulty": difficulty,
                    "concept_ids": [concept_id],
                    "evidence_ids": cited,
                    "rubric": [
                        {
                            "id": "C1",
                            "criterion": (
                                "Définition de la récursion"
                                if language == "fr"
                                else "Recursion definition"
                            ),
                            "description": (
                                "Explique qu'une fonction récursive s'appelle elle-même."
                                if language == "fr"
                                else "Explains that a recursive function calls itself."
                            ),
                            "weight": 1,
                        },
                        {
                            "id": "C2",
                            "criterion": "Cas de base" if language == "fr" else "Base case",
                            "description": (
                                "Explique que le cas de base arrête la récursion."
                                if language == "fr"
                                else "Explains that a base case stops the recursion."
                            ),
                            "weight": 1,
                        },
                    ],
                }
            )
            continue
        items.append(
            {
                "prompt": prompt,
                "choices": [
                    {"id": "A", "text": choice_texts[0]},
                    {"id": "B", "text": choice_texts[1]},
                ],
                "answer": "A",
                "tolerance": 0,
                "rationale": rationale_choice,
                "difficulty": difficulty,
                "concept_ids": [concept_id],
                "evidence_ids": cited,
            }
        )
    return json.dumps({"title": title, "items": items}, ensure_ascii=False)


async def test_generates_a_cited_multiple_choice_quiz_and_auto_approves(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    source, _source_page_id = await publish_source(app, database)
    concept_ids = ["ada.concept.recursion", "ada.concept.base-case"]
    fake_upstream.quiz_content = quiz_body(concepts=concept_ids)

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": concept_ids,
            "mode": "multiple_choice",
            "count": 2,
            "difficulty": "medium",
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    quiz = body["quiz"]

    assert quiz["course"] == "ada"
    assert quiz["mode"] == "multiple_choice"
    assert quiz["tier"] == "normal"
    assert quiz["status"] == "approved"
    assert quiz["ai_generated"] is True
    assert quiz["origin"] == "official"
    assert quiz["difficulty"] == "medium"
    assert quiz["concept_ids"] == concept_ids
    assert quiz["item_count"] == 2
    assert quiz["citation_count"] == 2
    assert quiz["provenance"]["model"] == "openai/gpt-4o-mini"
    assert quiz["provenance"]["attempts"] == 1
    assert quiz["provenance"]["evidence_count"] >= 1
    assert body["review_items"] == []

    item = quiz["items"][0]
    assert item["prompt"]
    assert item["choices"] == [
        {"id": "A", "text": "A recursive call"},
        {"id": "B", "text": "A base case"},
    ]
    assert item["answer_key"] == {"choice_id": "A"}
    assert item["rationale"]
    assert item["difficulty"] == "medium"
    assert item["concept_ids"] == ["ada.concept.recursion"]
    assert item["status"] == "approved"
    assert item["ai_generated"] is True

    citation = item["citations"][0]
    assert citation["source_id"] == str(source.id)
    assert citation["page"] == 1
    assert citation["quote"] == "Une fonction récursive s'appelle elle-même."
    assert citation["bbox"] == [0.0, 0.0, 1.0, 1.0]
    assert citation["resolved"] is True
    assert citation["issues"] == []
    assert citation["citation_anchor"].startswith(f"/sources/{source.id}")

    assert fake_upstream.quiz_requests[-1]["stream"] is False
    prompt = fake_upstream.quiz_requests[-1]["messages"][-1]["content"]
    assert "Une fonction récursive s'appelle elle-même." in prompt
    assert "ada.concept.recursion" in prompt
    assert "multiple-choice" in prompt


async def test_generates_a_numeric_quiz_with_a_deterministic_answer_key(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body(mode="numeric")

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "numeric",
            "count": 1,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    quiz = response.json()["quiz"]
    assert quiz["mode"] == "numeric"
    assert quiz["difficulty"] == "mixed"
    item = quiz["items"][0]
    assert item["choices"] == []
    assert item["answer_key"] == {"value": 3.14, "tolerance": 0.01}
    assert item["citations"][0]["quote"] == "Une fonction récursive s'appelle elle-même."
    assert item["citations"][0]["resolved"] is True


async def test_generated_items_follow_the_request_language(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body(
        title="Récursion",
        concepts=["ada.concept.recursion"],
        language="fr",
    )

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["Récursion"],
            "mode": "multiple_choice",
            "count": 1,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["language"] == "fr"
    assert body["language_source"] == "request"
    assert body["quiz"]["language"] == "fr"
    assert body["quiz"]["items"][0]["citations"][0]["quote"] == (
        "Une fonction récursive s'appelle elle-même."
    )
    prompt = fake_upstream.quiz_requests[-1]["messages"][-1]["content"]
    assert "French" in prompt
    assert "Une fonction récursive s'appelle elle-même." in prompt


async def test_generated_items_fall_back_to_the_account_language(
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
    fake_upstream.quiz_content = quiz_body(
        concepts=["ada.concept.recursion"],
        language="fr",
    )

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "multiple_choice",
            "count": 1,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["language"] == "fr"
    assert body["language_source"] == "ui"
    prompt = fake_upstream.quiz_requests[-1]["messages"][-1]["content"]
    assert "French" in prompt


async def test_explicit_request_language_overrides_detection(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body(title="Recursion", concepts=["ada.concept.recursion"])

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["Récursion"],
            "mode": "multiple_choice",
            "count": 1,
            "language": "en",
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["language"] == "en"
    assert body["language_source"] == "request"
    prompt = fake_upstream.quiz_requests[-1]["messages"][-1]["content"]
    assert "English" in prompt
    assert body["quiz"]["items"][0]["citations"][0]["quote"] == (
        "Une fonction récursive s'appelle elle-même."
    )


async def test_language_mismatch_is_rejected_then_retried_successfully(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    fake_upstream.quiz_contents = [
        quiz_body(concepts=["ada.concept.recursion"], language="en"),
        quiz_body(concepts=["ada.concept.recursion"], language="fr"),
    ]

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "multiple_choice",
            "count": 1,
            "language": "fr",
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    quiz = response.json()["quiz"]
    assert quiz["language"] == "fr"
    assert quiz["provenance"]["attempts"] == 2
    assert len(fake_upstream.quiz_requests) == 2


def duplicate_quiz_body() -> str:
    payload = json.loads(quiz_body())
    payload["items"].append(dict(payload["items"][0]))
    return json.dumps(payload, ensure_ascii=False)


def without_tolerance_body() -> str:
    payload = json.loads(quiz_body())
    payload["items"][0].pop("tolerance")
    return json.dumps(payload, ensure_ascii=False)


def uncover_quiz_body() -> str:
    payload = json.loads(quiz_body(concepts=["ada.concept.recursion"]))
    payload["items"][0]["concept_ids"] = ["ada.concept.recursion"]
    return json.dumps(payload, ensure_ascii=False)


@pytest.mark.parametrize(
    ("mode", "issue_code"),
    [
        ("invalid_schema", "quiz.validation.invalid_schema"),
        ("bad_answer_key", "quiz.validation.inconsistent_answer_key"),
    ],
)
async def test_invalid_schema_and_inconsistent_answer_keys_exhaust_the_retry_budget(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
    mode: str,
    issue_code: str,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    fake_upstream.quiz_mode = mode

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "multiple_choice",
            "count": 1,
        },
        headers=headers,
    )
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "quiz.validation_failed"
    assert error["details"]["attempts"] == 3
    assert error["details"]["draft_saved"] is True
    assert error["details"]["retryable"] is True
    assert len(fake_upstream.quiz_requests) == 3
    assert any(issue["code"] == issue_code for issue in error["details"]["validation_errors"])

    quiz_id = error["details"]["quiz_id"]
    saved = (await client.get(f"/api/quizzes/{quiz_id}")).json()["quiz"]
    assert saved["status"] == "failed"
    assert saved["items"] == []
    assert saved["provenance"]["requested_count"] == 1
    assert saved["provenance"]["mode"] == "multiple_choice"
    assert saved["concept_ids"] == ["ada.concept.recursion"]
    assert saved["error_detail"]["code"] == "quiz.validation_failed"
    assert saved["error_detail"]["attempts"] == 3
    assert len(saved["error_detail"]["raw_attempts"]) == 3

    listing = (await client.get("/api/quizzes", params={"status": "failed"})).json()["items"]
    assert [item["id"] for item in listing] == [quiz_id]


async def test_duplicate_stems_are_rejected_then_retried_successfully(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    fake_upstream.quiz_contents = [duplicate_quiz_body(), quiz_body()]

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "multiple_choice",
            "count": 2,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    quiz = response.json()["quiz"]
    assert quiz["provenance"]["attempts"] == 2
    assert len(fake_upstream.quiz_requests) == 2


async def test_duplicate_stems_exhaust_the_retry_budget(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    duplicate = duplicate_quiz_body()
    fake_upstream.quiz_contents = [duplicate, duplicate, duplicate]

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "multiple_choice",
            "count": 2,
        },
        headers=headers,
    )
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "quiz.validation_failed"
    assert any(
        issue["code"] == "quiz.validation.duplicate_stem"
        for issue in error["details"]["validation_errors"]
    )
    assert len(fake_upstream.quiz_requests) == 3


async def test_missing_tolerance_is_rejected_then_retried_successfully(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    fake_upstream.quiz_contents = [without_tolerance_body(), quiz_body()]

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "multiple_choice",
            "count": 1,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    quiz = response.json()["quiz"]
    assert quiz["provenance"]["attempts"] == 2
    assert len(fake_upstream.quiz_requests) == 2


async def test_uncited_items_are_rejected_then_retried_successfully(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    fake_upstream.quiz_contents = [quiz_body(evidence_ids=[]), quiz_body()]

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "multiple_choice",
            "count": 1,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    quiz = response.json()["quiz"]
    assert quiz["provenance"]["attempts"] == 2
    assert quiz["items"][0]["citations"]


async def test_uncovered_concepts_are_rejected_and_exhaust_the_retry_budget(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    uncovered = uncover_quiz_body()
    fake_upstream.quiz_contents = [uncovered, uncovered, uncovered]

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion", "ada.concept.base-case"],
            "mode": "multiple_choice",
            "count": 2,
        },
        headers=headers,
    )
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "quiz.validation_failed"
    assert any(
        issue["code"] == "quiz.validation.uncovered_concept"
        for issue in error["details"]["validation_errors"]
    )
    assert len(fake_upstream.quiz_requests) == 3


async def test_quiz_origin_reflects_student_notes(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database, kind="notes", title="Student notes")
    fake_upstream.quiz_content = quiz_body()

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "multiple_choice",
            "count": 1,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    quiz = response.json()["quiz"]
    assert quiz["origin"] == "student"
    assert quiz["status"] == "approved"


async def test_exam_critical_items_go_to_human_review(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database, kind="exam", title="ADA exam")
    fake_upstream.quiz_content = quiz_body()

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "multiple_choice",
            "count": 1,
            "exam_critical": True,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    quiz = body["quiz"]
    assert quiz["tier"] == "exam-critical"
    assert quiz["status"] == "pending_review"
    assert quiz["items"][0]["status"] == "pending_review"
    assert quiz["items"][0]["ai_generated"] is True

    assert len(body["review_items"]) == 1
    review_item = body["review_items"][0]
    assert review_item["kind"] == "quiz_item"
    assert review_item["tier"] == "exam-critical"
    assert review_item["status"] == "pending"
    assert review_item["target_id"] == quiz["items"][0]["id"]
    assert review_item["proposal"]["prompt"] == quiz["items"][0]["prompt"]
    assert review_item["proposal"]["citations"] == quiz["items"][0]["citations"]
    assert review_item["evidence"]["required"] is True
    assert review_item["evidence"]["satisfied"] is True

    queue = (
        await client.get(
            "/api/review/items",
            params={"kind": "quiz_item", "status": "pending"},
        )
    ).json()["items"]
    assert [item["id"] for item in queue] == [review_item["id"]]


async def test_approving_an_exam_critical_item_unlocks_the_quiz(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database, kind="exam", title="ADA exam")
    fake_upstream.quiz_content = quiz_body()

    created = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "multiple_choice",
            "count": 1,
            "exam_critical": True,
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    quiz_id = body["quiz"]["id"]
    review_item = body["review_items"][0]

    decided = await client.post(
        f"/api/review/items/{review_item['id']}/decide",
        json={"decision": "approved"},
        headers=headers,
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["item"]["status"] == "approved"

    detail = (await client.get(f"/api/quizzes/{quiz_id}")).json()["quiz"]
    assert detail["status"] == "approved"
    assert detail["items"][0]["status"] == "approved"
    assert detail["provenance"]["reviewed_at"]


async def test_rejecting_an_exam_critical_item_fails_the_quiz(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database, kind="exam", title="ADA exam")
    fake_upstream.quiz_content = quiz_body()

    created = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "multiple_choice",
            "count": 1,
            "exam_critical": True,
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    quiz_id = body["quiz"]["id"]
    review_item = body["review_items"][0]

    decided = await client.post(
        f"/api/review/items/{review_item['id']}/decide",
        json={"decision": "rejected", "reason": "The item is ambiguous."},
        headers=headers,
    )
    assert decided.status_code == 200, decided.text

    detail = (await client.get(f"/api/quizzes/{quiz_id}")).json()["quiz"]
    assert detail["status"] == "failed"
    assert detail["items"][0]["status"] == "rejected"
    assert detail["error_detail"]["code"] == "quiz.review_rejected"


async def test_exam_critical_generation_requires_official_evidence(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database, kind="notes", title="Student notes")

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "multiple_choice",
            "count": 1,
            "exam_critical": True,
        },
        headers=headers,
    )
    assert response.status_code == 409, response.text
    error = response.json()["error"]
    assert error["code"] == "quiz.evidence_unavailable"
    assert error["details"]["requires_official"] is True
    assert fake_upstream.quiz_requests == []


async def test_generation_without_approved_evidence_is_refused_before_the_router(
    client: httpx.AsyncClient,
    login,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "multiple_choice",
            "count": 1,
        },
        headers=headers,
    )
    assert response.status_code == 409, response.text
    error = response.json()["error"]
    assert error["code"] == "quiz.evidence_unavailable"
    assert error["details"]["draft_saved"] is True
    assert error["details"]["quiz_id"]
    assert fake_upstream.quiz_requests == []


async def test_cross_course_concepts_are_rejected(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["euler.concept.gradient"],
            "mode": "multiple_choice",
        },
        headers=headers,
    )
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "quiz.invalid_concept_course"
    assert fake_upstream.quiz_requests == []


async def test_router_failure_preserves_a_retryable_draft(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    fake_upstream.quiz_status = 503

    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "numeric",
            "count": 2,
            "difficulty": "hard",
        },
        headers=headers,
    )
    assert response.status_code == 502, response.text
    error = response.json()["error"]
    assert error["code"] == "quiz.router_error"
    assert error["details"]["draft_saved"] is True
    assert error["details"]["retryable"] is True
    assert error["details"]["attempts"] == 1
    quiz_id = error["details"]["quiz_id"]
    assert quiz_id

    saved = (await client.get(f"/api/quizzes/{quiz_id}")).json()["quiz"]
    assert saved["status"] == "failed"
    assert saved["mode"] == "numeric"
    assert saved["difficulty"] == "hard"
    assert saved["provenance"]["requested_count"] == 2
    assert saved["provenance"]["requested_difficulty"] == "hard"
    assert saved["error_detail"]["code"] == "quiz.router_error"
    assert saved["error_detail"]["raw_attempts"] == []
    assert saved["items"] == []

    failed = (await client.get("/api/quizzes", params={"status": "failed"})).json()["items"]
    assert [item["id"] for item in failed] == [quiz_id]
    assert failed[0]["error"]["code"] == "quiz.router_error"


async def test_quiz_list_and_detail_show_provenance_citations_and_statuses(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body()

    created = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "multiple_choice",
            "count": 1,
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    quiz_id = created.json()["quiz"]["id"]

    listing = await client.get("/api/quizzes", params={"course": "ada"})
    assert listing.status_code == 200, listing.text
    items = listing.json()["items"]
    assert len(items) == 1
    summary = items[0]
    assert summary["id"] == quiz_id
    assert summary["status"] == "approved"
    assert summary["difficulty"] == "mixed"
    assert summary["ai_generated"] is True
    assert summary["origin"] == "official"
    assert summary["item_count"] == 1
    assert summary["citation_count"] == 1
    assert summary["provenance"]["model"] == "openai/gpt-4o-mini"
    assert summary["provenance"]["evidence_count"] >= 1

    detail = await client.get(f"/api/quizzes/{quiz_id}")
    assert detail.status_code == 200, detail.text
    quiz = detail.json()["quiz"]
    assert quiz["title"] == "Recursion practice"
    assert quiz["status"] == "approved"
    assert quiz["items"][0]["citations"][0]["citation_anchor"].startswith("/sources/")

    missing = await client.get("/api/quizzes/00000000-0000-0000-0000-000000000000")
    assert missing.status_code == 404, missing.text
    assert missing.json()["error"]["code"] == "quiz.not_found"
