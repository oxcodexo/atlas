from __future__ import annotations

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import update

from atlas.db import Database
from atlas.models import ConceptMastery, utcnow
from atlas.progress import band_for, confidence_for, decay_estimate
from tests.test_drafting import publish_source
from tests.test_mcp import seed_source
from tests.test_sources import authenticate


async def create_quiz_for(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    fake_upstream,
    app,
    database: Database,
    *,
    course: str,
    concept_ids: list[str],
    difficulty: str = "medium",
) -> dict:
    await publish_source(app, database, course=course)
    fake_upstream.quiz_content = None
    response = await client.post(
        "/api/quizzes/generate",
        json={
            "course": course,
            "concept_ids": concept_ids,
            "mode": "multiple_choice",
            "count": len(concept_ids),
            "difficulty": difficulty,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["quiz"]


async def submit_quiz(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    quiz: dict,
    *,
    correct: bool,
) -> dict:
    choice = "A" if correct else "B"
    response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [{"item_id": item["id"], "choice_id": choice} for item in quiz["items"]],
            "duration_seconds": 30,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["attempt"]


def test_confidence_starts_at_zero_and_rises_with_posterior_evidence() -> None:
    assert confidence_for(2.0, 2.0) == pytest.approx(0.0)
    assert confidence_for(3.5, 2.0) > confidence_for(2.0, 2.0)
    assert confidence_for(8.0, 2.0) > confidence_for(3.5, 2.0)
    assert 0.0 <= confidence_for(8.0, 2.0) <= 1.0


def test_bands_use_strict_weak_and_strong_thresholds() -> None:
    assert band_for(0.39) == "weak"
    assert band_for(0.4) == "developing"
    assert band_for(0.55) == "developing"
    assert band_for(0.7) == "developing"
    assert band_for(0.71) == "strong"


def test_decay_moves_the_posterior_toward_the_prior_with_a_thirty_day_half_life() -> None:
    now = utcnow()
    alpha, beta = decay_estimate(
        3.5,
        2.0,
        last_evidence_at=now - timedelta(days=30),
        now=now,
    )
    assert alpha == pytest.approx(2.75)
    assert beta == pytest.approx(2.0)

    alpha, beta = decay_estimate(
        3.5,
        2.0,
        last_evidence_at=now - timedelta(days=60),
        now=now,
    )
    assert alpha == pytest.approx(2.375)
    assert beta == pytest.approx(2.0)


async def test_a_quiz_attempt_updates_mastery_from_weighted_item_scores(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    quiz = await create_quiz_for(
        client,
        headers,
        fake_upstream,
        app,
        database,
        course="ada",
        concept_ids=["ada.concept.recursion"],
        difficulty="medium",
    )
    attempt = await submit_quiz(client, headers, quiz, correct=True)
    assert attempt["score"] == 1.0

    response = await client.get("/api/progress", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    concept = body["concepts"][0]
    assert concept["concept_id"] == "ada.concept.recursion"
    assert concept["alpha"] == pytest.approx(3.5)
    assert concept["beta"] == pytest.approx(2.0)
    assert concept["mastery"] == pytest.approx(3.5 / 5.5)
    assert concept["confidence"] > 0
    assert concept["band"] == "developing"
    assert concept["attempt_count"] == 1
    assert concept["last_evidence_at"] is not None
    assert body["recent_attempts"][0]["id"] == attempt["id"]
    assert body["last_updated_at"] == concept["last_evidence_at"]


async def test_harder_items_carry_more_weight_than_easy_items(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    easy = await create_quiz_for(
        client,
        headers,
        fake_upstream,
        app,
        database,
        course="ada",
        concept_ids=["ada.concept.recursion"],
        difficulty="easy",
    )
    await submit_quiz(client, headers, easy, correct=True)

    hard = await create_quiz_for(
        client,
        headers,
        fake_upstream,
        app,
        database,
        course="ada",
        concept_ids=["ada.concept.recursion"],
        difficulty="hard",
    )
    await submit_quiz(client, headers, hard, correct=False)

    response = await client.get("/api/progress/concepts/ada.concept.recursion", headers=headers)
    assert response.status_code == 200, response.text
    concept = response.json()["concept"]
    # Easy correct adds 1.0 to alpha; hard incorrect adds 2.0 to beta.
    assert concept["alpha"] == pytest.approx(3.0)
    assert concept["beta"] == pytest.approx(4.0)
    assert concept["mastery"] == pytest.approx(3.0 / 7.0)
    assert concept["band"] == "developing"
    assert len(concept["supporting_attempts"]) == 2


async def test_mastery_decays_in_the_progress_response_when_not_practiced(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    quiz = await create_quiz_for(
        client,
        headers,
        fake_upstream,
        app,
        database,
        course="ada",
        concept_ids=["ada.concept.recursion"],
        difficulty="medium",
    )
    await submit_quiz(client, headers, quiz, correct=True)

    async with database.session() as session:
        await session.execute(
            update(ConceptMastery).values(last_evidence_at=utcnow() - timedelta(days=30))
        )
        await session.commit()

    response = await client.get("/api/progress/concepts/ada.concept.recursion", headers=headers)
    assert response.status_code == 200, response.text
    concept = response.json()["concept"]
    assert concept["alpha"] == pytest.approx(2.75, abs=0.01)
    assert concept["beta"] == pytest.approx(2.0, abs=0.01)
    assert concept["mastery"] == pytest.approx(2.75 / 4.75, abs=0.01)


async def test_progress_dashboard_filters_by_course_and_suggests_the_weakest_concept(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    ada = await create_quiz_for(
        client,
        headers,
        fake_upstream,
        app,
        database,
        course="ada",
        concept_ids=["ada.concept.recursion"],
    )
    await submit_quiz(client, headers, ada, correct=True)

    euler = await create_quiz_for(
        client,
        headers,
        fake_upstream,
        app,
        database,
        course="euler",
        concept_ids=["euler.concept.matrices"],
    )
    await submit_quiz(client, headers, euler, correct=False)

    response = await client.get("/api/progress", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert {item["course"] for item in body["concepts"]} == {"ada", "euler"}
    assert len(body["recent_attempts"]) == 2
    assert body["suggested_next"]["concept_id"] == "euler.concept.matrices"
    assert body["suggested_next"]["band"] == "weak"
    assert [item["concept_id"] for item in body["weak_concepts"]] == ["euler.concept.matrices"]

    filtered = await client.get("/api/progress?course=ada", headers=headers)
    assert filtered.status_code == 200, filtered.text
    filtered_body = filtered.json()
    assert [item["concept_id"] for item in filtered_body["concepts"]] == ["ada.concept.recursion"]
    assert [item["course"] for item in filtered_body["recent_attempts"]] == ["ada"]
    assert filtered_body["suggested_next"]["concept_id"] == "ada.concept.recursion"
    assert filtered_body["weak_concepts"] == []


async def test_prerequisites_are_displayed_but_mastery_is_not_propagated(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    async with app.state.db.session() as session:
        prerequisite, _, _ = await app.state.wiki.create_draft_page(
            session,
            actor="student",
            course="ada",
            page_type="concept",
            title="Functions",
            body="A function packages reusable behaviour.",
            origin="student",
            ai_generated=False,
        )
        await app.state.wiki.review_page(
            session,
            actor="student",
            page_id=prerequisite.id,
            status="approved",
        )
        dependent, _, _ = await app.state.wiki.create_draft_page(
            session,
            actor="student",
            course="ada",
            page_type="concept",
            title="Recursion",
            body="A recursive function calls itself.",
            origin="student",
            ai_generated=False,
            extra_frontmatter={"prerequisites": [prerequisite.id]},
        )
        await app.state.wiki.review_page(
            session,
            actor="student",
            page_id=dependent.id,
            status="approved",
        )

    quiz = await create_quiz_for(
        client,
        headers,
        fake_upstream,
        app,
        database,
        course="ada",
        concept_ids=[prerequisite.id],
    )
    await submit_quiz(client, headers, quiz, correct=True)

    detail = await client.get(
        f"/api/progress/concepts/{dependent.id}",
        headers=headers,
    )
    assert detail.status_code == 200, detail.text
    concept = detail.json()["concept"]
    assert concept["label"] == "Recursion"
    assert concept["mastery"] == pytest.approx(0.5)
    assert concept["band"] == "developing"
    assert [item["concept_id"] for item in concept["prerequisites"]] == [prerequisite.id]
    prerequisite_estimate = concept["prerequisites"][0]
    assert prerequisite_estimate["mastery"] == pytest.approx(3.5 / 5.5)
    assert concept["supporting_attempts"] == []

    practiced = await client.get(
        f"/api/progress/concepts/{prerequisite.id}",
        headers=headers,
    )
    assert practiced.status_code == 200, practiced.text
    practiced_concept = practiced.json()["concept"]
    assert len(practiced_concept["supporting_attempts"]) == 1
    assert practiced_concept["supporting_attempts"][0]["items"][0]["is_correct"] is True


async def test_progress_attempt_history_filters_by_concept(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    quiz = await create_quiz_for(
        client,
        headers,
        fake_upstream,
        app,
        database,
        course="ada",
        concept_ids=["ada.concept.recursion"],
    )
    attempt = await submit_quiz(client, headers, quiz, correct=False)

    response = await client.get(
        "/api/progress/attempts?concept_id=ada.concept.recursion",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [item["id"] for item in items] == [attempt["id"]]
    assert items[0]["quiz_title"]
    assert items[0]["band"] == "weak"

    missing = await client.get(
        "/api/progress/concepts/ada.concept.unknown",
        headers=headers,
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "progress.concept_not_found"


async def test_new_evidence_applies_decay_before_updating_the_posterior(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    first = await create_quiz_for(
        client,
        headers,
        fake_upstream,
        app,
        database,
        course="ada",
        concept_ids=["ada.concept.recursion"],
    )
    await submit_quiz(client, headers, first, correct=True)

    async with database.session() as session:
        await session.execute(
            update(ConceptMastery).values(last_evidence_at=utcnow() - timedelta(days=30))
        )
        await session.commit()

    second = await create_quiz_for(
        client,
        headers,
        fake_upstream,
        app,
        database,
        course="ada",
        concept_ids=["ada.concept.recursion"],
    )
    await submit_quiz(client, headers, second, correct=True)

    response = await client.get(
        "/api/progress/concepts/ada.concept.recursion",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    concept = response.json()["concept"]
    # Beta(3.5, 2) decays to Beta(2.75, 2) before the second medium success.
    assert concept["alpha"] == pytest.approx(4.25)
    assert concept["beta"] == pytest.approx(2.0)
    assert concept["attempt_count"] == 2


async def test_progress_overview_without_attempts_has_no_last_updated_at(
    client: httpx.AsyncClient,
    login,
) -> None:
    headers = await authenticate(client, login)
    response = await client.get("/api/progress", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["concepts"] == []
    assert body["weak_concepts"] == []
    assert body["suggested_next"] is None
    assert body["last_updated_at"] is None


async def test_progress_excludes_sensitive_concepts_links_and_attempts(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    personal_source, _ = await seed_source(
        database,
        course="ada",
        sensitivity="personal",
        title="Private recursion notes",
        text="Private recursion notes stay local.",
    )
    async with app.state.db.session() as session:
        hidden_personal, _, _ = await app.state.wiki.create_draft_page(
            session,
            actor="student",
            course="ada",
            page_type="concept",
            title="Private recursion",
            body="Local-only recursion notes.",
            origin="student",
            ai_generated=False,
            extra_frontmatter={"sensitivity": "personal"},
        )
        await app.state.wiki.review_page(
            session,
            actor="student",
            page_id=hidden_personal.id,
            status="approved",
        )
        hidden_evidence, _, _ = await app.state.wiki.create_draft_page(
            session,
            actor="student",
            course="ada",
            page_type="concept",
            title="Restricted recursion",
            body="A concept backed by local-only evidence.",
            origin="student",
            ai_generated=False,
            sources=[
                {
                    "source_id": personal_source,
                    "page": 1,
                    "quote": "Private recursion notes stay local.",
                    "bbox": [0.1, 0.1, 0.9, 0.2],
                }
            ],
        )
        await app.state.wiki.review_page(
            session,
            actor="student",
            page_id=hidden_evidence.id,
            status="approved",
        )
        visible, _, _ = await app.state.wiki.create_draft_page(
            session,
            actor="student",
            course="ada",
            page_type="concept",
            title="Visible recursion",
            body="A recursive function calls itself.",
            origin="student",
            ai_generated=False,
            extra_frontmatter={"prerequisites": [hidden_personal.id]},
        )
        await app.state.wiki.review_page(
            session,
            actor="student",
            page_id=visible.id,
            status="approved",
        )
        hidden_dependent, _, _ = await app.state.wiki.create_draft_page(
            session,
            actor="student",
            course="ada",
            page_type="concept",
            title="Private dependent",
            body="A local-only dependent concept.",
            origin="student",
            ai_generated=False,
            extra_frontmatter={
                "sensitivity": "personal",
                "prerequisites": [visible.id],
            },
        )
        await app.state.wiki.review_page(
            session,
            actor="student",
            page_id=hidden_dependent.id,
            status="approved",
        )

    visible_quiz = await create_quiz_for(
        client,
        headers,
        fake_upstream,
        app,
        database,
        course="ada",
        concept_ids=[visible.id],
    )
    visible_attempt = await submit_quiz(client, headers, visible_quiz, correct=False)
    hidden_quiz = await create_quiz_for(
        client,
        headers,
        fake_upstream,
        app,
        database,
        course="ada",
        concept_ids=[hidden_evidence.id],
    )
    await submit_quiz(client, headers, hidden_quiz, correct=True)

    overview = await client.get("/api/progress", headers=headers)
    assert overview.status_code == 200, overview.text
    body = overview.json()
    assert [item["concept_id"] for item in body["concepts"]] == [visible.id]
    assert [item["id"] for item in body["recent_attempts"]] == [visible_attempt["id"]]
    assert [item["concept_id"] for item in body["weak_concepts"]] == [visible.id]
    assert body["suggested_next"]["concept_id"] == visible.id
    assert body["last_updated_at"] == body["recent_attempts"][0]["submitted_at"]

    visible_detail = await client.get(
        f"/api/progress/concepts/{visible.id}",
        headers=headers,
    )
    assert visible_detail.status_code == 200, visible_detail.text
    detail = visible_detail.json()["concept"]
    assert detail["prerequisites"] == []
    assert detail["prerequisite_of"] == []
    assert [item["id"] for item in detail["supporting_attempts"]] == [visible_attempt["id"]]

    attempts = await client.get("/api/progress/attempts", headers=headers)
    assert attempts.status_code == 200, attempts.text
    assert [item["id"] for item in attempts.json()["items"]] == [visible_attempt["id"]]
    hidden_attempts = await client.get(
        f"/api/progress/attempts?concept_id={hidden_evidence.id}",
        headers=headers,
    )
    assert hidden_attempts.status_code == 200, hidden_attempts.text
    assert hidden_attempts.json()["items"] == []

    personal = await client.get(
        f"/api/progress/concepts/{hidden_personal.id}",
        headers=headers,
    )
    assert personal.status_code == 403, personal.text
    assert personal.json()["error"]["code"] == "progress.sensitivity_blocked"
    assert personal.json()["error"]["details"] == {
        "concept_id": hidden_personal.id,
        "sensitivity": "personal",
    }

    evidence_hidden = await client.get(
        f"/api/progress/concepts/{hidden_evidence.id}",
        headers=headers,
    )
    assert evidence_hidden.status_code == 404, evidence_hidden.text
    assert evidence_hidden.json()["error"]["code"] == "progress.concept_not_found"

    dependent = await client.get(
        f"/api/progress/concepts/{hidden_dependent.id}",
        headers=headers,
    )
    assert dependent.status_code == 403, dependent.text
    assert dependent.json()["error"]["code"] == "progress.sensitivity_blocked"
