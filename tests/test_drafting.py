from __future__ import annotations

import json
import uuid

import httpx

from atlas.db import Database
from atlas.models import Source, SourcePage
from tests.test_sources import authenticate


async def publish_source(
    app,
    database: Database,
    *,
    text: str = "Une fonction récursive s'appelle elle-même.",
    title: str = "ADA slides",
    kind: str = "slides",
    course: str = "ada",
) -> tuple[Source, str]:
    source = Source(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        course=course,
        kind=kind,
        sensitivity="course",
        title=title,
        filename="ada.pdf",
        media_type="application/pdf",
        sha256=uuid.uuid4().hex * 2,
        size_bytes=2048,
        version=1,
        status="ready",
        storage_path="/tmp/ada.pdf",
        page_count=1,
    )
    page = SourcePage(
        source_id=source.id,
        page_number=1,
        engine="docling",
        markdown=text,
        text=text,
        quality_score=0.95,
        quality_status="pass",
        language="fr",
        blocks=[],
    )
    async with database.session() as session:
        session.add(source)
        session.add(page)
        await session.commit()
    async with app.state.db.session() as session:
        wiki_page = await app.state.wiki.publish_source(session, source.id)
    assert wiki_page is not None
    return source, wiki_page.id


def drafting_body(
    *,
    title: str = "Récursion",
    claims: list[dict[str, object]] | None = None,
    concepts: list[str] | None = None,
    tags: list[str] | None = None,
) -> str:
    return json.dumps(
        {
            "title": title,
            "claims": claims
            or [
                {
                    "text": "Une fonction récursive s'appelle elle-même.",
                    "evidence_ids": ["E1"],
                },
                {
                    "text": "Chaque appel doit se rapprocher d'un cas de base.",
                    "evidence_ids": ["E1"],
                },
            ],
            "concepts": concepts or ["ada.concept.recursion"],
            "tags": tags or ["python", "récursion"],
        },
        ensure_ascii=False,
    )


async def test_drafting_creates_a_cited_ai_concept_in_the_request_language(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
    settings,
) -> None:
    headers = await authenticate(client, login)
    source, _source_page_id = await publish_source(app, database)
    fake_upstream.drafting_content = drafting_body()

    response = await client.post(
        "/api/wiki/concepts/draft",
        json={"course": "ada", "topic": "Récursion"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    page = body["page"]

    assert body["language"] == "fr"
    assert page["type"] == "concept"
    assert page["status"] == "draft"
    assert page["ai_generated"] is True
    assert page["origin"] == "official"
    assert page["concepts"] == ["ada.concept.recursion"]
    assert page["tags"] == ["python", "récursion"]
    assert page["sources"] == [
        {
            "source_id": str(source.id),
            "page": 1,
            "quote": "Une fonction récursive s'appelle elle-même.",
            "bbox": [0.0, 0.0, 1.0, 1.0],
        }
    ]
    assert "Une fonction récursive s'appelle elle-même." in page["body"]
    assert "[1]" in page["body"]
    assert "[View source](/sources/" in page["body"]

    assert body["review_item"]["kind"] == "wiki_page"
    assert body["review_item"]["target_id"] == page["id"]
    assert body["review_item"]["tier"] == "normal"
    assert body["review_item"]["status"] == "pending"
    assert fake_upstream.drafting_requests[-1]["stream"] is False

    prompt = fake_upstream.drafting_requests[-1]["messages"][-1]["content"]
    assert "French" in prompt
    assert "Une fonction récursive" in prompt

    course_index = (settings.wiki_dir / "ada" / "index.md").read_text(encoding="utf-8")
    assert page["title"] in course_index


async def test_drafting_falls_back_to_the_account_language_when_the_topic_is_ambiguous(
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
    fake_upstream.drafting_content = drafting_body(title="Concept Ada")

    response = await client.post(
        "/api/wiki/concepts/draft",
        json={"course": "ada", "topic": "Ada"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["language"] == "fr"
    assert body["language_source"] == "ui"
    prompt = fake_upstream.drafting_requests[-1]["messages"][-1]["content"]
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
    fake_upstream.drafting_content = drafting_body(title="Recursion")

    response = await client.post(
        "/api/wiki/concepts/draft",
        json={"course": "ada", "topic": "Récursion", "language": "en"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["language"] == "en"
    assert "Une fonction récursive s'appelle elle-même." in body["page"]["body"]
    prompt = fake_upstream.drafting_requests[-1]["messages"][-1]["content"]
    assert "English" in prompt


async def test_accentless_french_signal_words_detect_the_request_language(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    fake_upstream.drafting_content = drafting_body()

    response = await client.post(
        "/api/wiki/concepts/draft",
        json={"course": "ada", "topic": "une fonction"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["language"] == "fr"
    assert response.json()["language_source"] == "request"


async def test_an_ambiguous_english_name_falls_back_to_the_ui_language(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(
        app,
        database,
        title="De Morgan slides",
        text="De Morgan's laws describe set complement.",
    )
    fake_upstream.drafting_content = drafting_body(title="De Morgan's laws")

    response = await client.post(
        "/api/wiki/concepts/draft",
        json={"course": "ada", "topic": "De Morgan's laws"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["language"] == "en"
    assert response.json()["language_source"] == "ui"


async def test_drafting_without_approved_evidence_is_refused_before_the_router(
    client: httpx.AsyncClient,
    login,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)

    response = await client.post(
        "/api/wiki/concepts/draft",
        json={"course": "ada", "topic": "Récursion"},
        headers=headers,
    )
    assert response.status_code == 409, response.text
    error = response.json()["error"]
    assert error["code"] == "drafting.evidence_unavailable"
    assert fake_upstream.drafting_requests == []


async def test_uncited_or_invented_citations_are_rejected_before_review(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)

    for mode in ("missing_citation", "unknown_evidence"):
        fake_upstream.drafting_mode = mode
        response = await client.post(
            "/api/wiki/concepts/draft",
            json={"course": "ada", "topic": "Récursion"},
            headers=headers,
        )
        assert response.status_code == 422, response.text
        error = response.json()["error"]
        assert error["code"] == "drafting.citations_invalid"
        assert error["details"]["citation_errors"]

    pages = (await client.get("/api/wiki/pages", params={"type": "concept"})).json()["items"]
    assert pages == []
    review = (await client.get("/api/review/items", params={"status": "pending"})).json()["items"]
    assert review == []


async def test_router_failure_saves_a_retryable_draft_and_reports_a_clear_error(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    fake_upstream.drafting_status = 503

    response = await client.post(
        "/api/wiki/concepts/draft",
        json={"course": "ada", "topic": "Récursion"},
        headers=headers,
    )
    assert response.status_code == 502, response.text
    error = response.json()["error"]
    assert error["code"] == "drafting.router_error"
    assert error["details"]["draft_saved"] is True
    assert error["details"]["retryable"] is True
    page_id = error["details"]["page_id"]
    assert page_id

    saved = (await client.get(f"/api/wiki/pages/{page_id}")).json()["page"]
    assert saved["status"] == "draft"
    assert saved["ai_generated"] is True
    assert saved["sources"] == []
    assert "n'a pas encore pu être généré" in saved["body"]
    assert saved["frontmatter"]["drafting"]["status"] == "failed"
    assert saved["frontmatter"]["drafting"]["language"] == "fr"
    assert saved["frontmatter"]["drafting"]["error_code"] == "drafting.router_error"

    review = (await client.get("/api/review/items", params={"status": "pending"})).json()["items"]
    assert review == []

    edited = await client.put(
        f"/api/wiki/pages/{page_id}",
        json={"body": "A student revision of the saved request."},
        headers=headers,
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["page"]["body"] == "A student revision of the saved request."

    fake_upstream.drafting_status = 200
    fake_upstream.drafting_content = drafting_body()
    retried = await client.post(
        "/api/wiki/concepts/draft",
        json={"course": "ada", "topic": "Récursion"},
        headers=headers,
    )
    assert retried.status_code == 201, retried.text
    assert retried.json()["review_item"]["status"] == "pending"


async def test_an_uncited_ai_concept_cannot_be_approved(
    client: httpx.AsyncClient,
    login,
    app,
) -> None:
    headers = await authenticate(client, login)
    async with app.state.db.session() as session:
        page, _lint, _commit = await app.state.wiki.create_draft_page(
            session,
            actor="atlas",
            course="ada",
            page_type="concept",
            title="Uncited recursion",
            body="A recursive function calls itself.",
            origin="ai",
            ai_generated=True,
        )

    blocked = await client.post(f"/api/wiki/pages/{page.id}/approve", headers=headers)
    assert blocked.status_code == 409, blocked.text
    error = blocked.json()["error"]
    assert error["code"] == "review.evidence_required"
    assert error["details"]["required"] is True
    assert error["details"]["satisfied"] is False
    assert error["details"]["block_reason"] == "review.evidence.missing"
    assert (await client.get(f"/api/wiki/pages/{page.id}")).json()["page"]["status"] == "draft"


async def test_an_ai_concept_with_invalid_evidence_cannot_be_approved(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    source, _source_page_id = await publish_source(app, database)
    async with app.state.db.session() as session:
        page, _lint, _commit = await app.state.wiki.create_draft_page(
            session,
            actor="atlas",
            course="ada",
            page_type="concept",
            title="Invalidly cited recursion",
            body="A recursive function calls itself.",
            origin="official",
            ai_generated=True,
            sources=[
                {
                    "source_id": str(source.id),
                    "page": 1,
                    "quote": "This quote is not on the source page.",
                    "bbox": [0.0, 0.0, 1.0, 1.0],
                }
            ],
        )

    blocked = await client.post(f"/api/wiki/pages/{page.id}/approve", headers=headers)
    assert blocked.status_code == 409, blocked.text
    error = blocked.json()["error"]
    assert error["code"] == "review.evidence_required"
    assert error["details"]["satisfied"] is False
    assert error["details"]["clean"] == 0
    assert error["details"]["block_reason"] == "review.evidence.invalid"


async def test_exam_critical_drafts_enter_the_exam_critical_tier(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database, kind="exam", title="ADA exam")
    fake_upstream.drafting_content = drafting_body()

    response = await client.post(
        "/api/wiki/concepts/draft",
        json={"course": "ada", "topic": "Récursion", "exam_critical": True},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["page"]["frontmatter"]["exam_critical"] is True
    assert body["review_item"]["tier"] == "exam-critical"
    assert body["review_item"]["evidence"]["required"] is True
    assert body["review_item"]["evidence"]["satisfied"] is True


async def test_exam_critical_drafting_requires_official_or_external_evidence(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database, kind="notes", title="Student notes")

    response = await client.post(
        "/api/wiki/concepts/draft",
        json={"course": "ada", "topic": "Récursion", "exam_critical": True},
        headers=headers,
    )
    assert response.status_code == 409, response.text
    error = response.json()["error"]
    assert error["code"] == "drafting.evidence_unavailable"
    assert error["details"]["requires_official"] is True
    assert fake_upstream.drafting_requests == []


async def test_approval_commits_the_draft_and_updates_the_canonical_index(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    fake_upstream.drafting_content = drafting_body()

    created = await client.post(
        "/api/wiki/concepts/draft",
        json={"course": "ada", "topic": "Récursion"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    item_id = body["review_item"]["id"]
    page_id = body["page"]["id"]

    before = await client.get(
        "/api/wiki/pages",
        params={"status": "approved", "q": "Récursion", "type": "concept"},
    )
    assert before.json()["items"] == []

    approved = await client.post(
        f"/api/review/items/{item_id}/decide",
        json={"decision": "approved", "reason": "Evidence checked."},
        headers=headers,
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["item"]["commit"]

    page = (await client.get(f"/api/wiki/pages/{page_id}")).json()["page"]
    assert page["status"] == "approved"
    assert page["reviewed_by"] == "student"

    after = await client.get(
        "/api/wiki/pages",
        params={"status": "approved", "q": "Récursion", "type": "concept"},
    )
    assert [item["id"] for item in after.json()["items"]] == [page_id]

    history = (await client.get(f"/api/wiki/pages/{page_id}/history")).json()["items"]
    assert history[0]["action"] == "approve"

    approved_index = (app.state.settings.wiki_dir / "ada" / "index.md").read_text(encoding="utf-8")
    assert page["title"] in approved_index


async def test_rejection_keeps_the_draft_out_of_canonical_retrieval(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    fake_upstream.drafting_content = drafting_body(title="Rejected recursion")

    created = await client.post(
        "/api/wiki/concepts/draft",
        json={"course": "ada", "topic": "Récursion"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    item_id = body["review_item"]["id"]
    page_id = body["page"]["id"]

    rejected = await client.post(
        f"/api/review/items/{item_id}/decide",
        json={"decision": "rejected", "reason": "The wording needs work."},
        headers=headers,
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["item"]["status"] == "rejected"

    page = (await client.get(f"/api/wiki/pages/{page_id}")).json()["page"]
    assert page["status"] == "draft"

    canonical = await client.get(
        "/api/wiki/pages",
        params={"status": "approved", "q": "Rejected recursion", "type": "concept"},
    )
    assert canonical.json()["items"] == []
