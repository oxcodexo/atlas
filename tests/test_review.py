from __future__ import annotations

import uuid

import httpx
import yaml

from atlas.db import Database
from atlas.models import Source, SourcePage
from tests.test_sources import authenticate
from tests.test_wiki import create_note, git, read_frontmatter


async def submit_review(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    **payload: object,
) -> httpx.Response:
    return await client.post("/api/review/items", json=payload, headers=headers)


async def decide_review(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    item_id: str,
    decision: str,
    *,
    reason: str | None = None,
) -> httpx.Response:
    return await client.post(
        f"/api/review/items/{item_id}/decide",
        json={"decision": decision, "reason": reason},
        headers=headers,
    )


async def add_source_page(
    database: Database,
    *,
    kind: str = "slides",
    text: str = "Une fonction récursive s'appelle elle-même.",
) -> tuple[Source, SourcePage]:
    source = Source(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        course="ada",
        kind=kind,
        sensitivity="course",
        title="ADA slides",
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
    return source, page


async def test_pending_review_count_comes_from_the_server_not_a_page_of_items(
    client: httpx.AsyncClient, login
) -> None:
    headers = await authenticate(client, login)
    item_ids: list[str] = []
    for index in range(2):
        page = (
            await create_note(
                client,
                headers,
                title=f"Pending count {index}",
                body="A recursive function calls itself.",
            )
        ).json()["page"]
        response = await submit_review(
            client,
            headers,
            kind="wiki_page",
            target_id=page["id"],
        )
        assert response.status_code == 201, response.text
        item_ids.append(response.json()["item"]["id"])

    listing = await client.get("/api/review/items", params={"status": "pending", "limit": 1})
    assert listing.status_code == 200, listing.text
    assert len(listing.json()["items"]) == 1

    count = await client.get("/api/review/pending-count")
    assert count.status_code == 200, count.text
    assert count.json()["pending_count"] == 2

    closed = await decide_review(
        client,
        headers,
        item_ids[0],
        "changes_requested",
        reason="Needs an example.",
    )
    assert closed.status_code == 200, closed.text

    count = await client.get("/api/review/pending-count")
    assert count.json()["pending_count"] == 1


async def test_review_queue_approves_a_draft_with_a_diff_git_commit_and_audit(
    client: httpx.AsyncClient, login, settings
) -> None:
    headers = await authenticate(client, login)
    page = (
        await create_note(
            client,
            headers,
            title="Reviewable recursion",
            body="A recursive function calls itself.",
        )
    ).json()["page"]

    response = await submit_review(
        client,
        headers,
        kind="wiki_page",
        target_id=page["id"],
        tier="normal",
        reason="Ready for a human read.",
    )
    assert response.status_code == 201, response.text
    item = response.json()["item"]

    assert item["status"] == "pending"
    assert item["tier"] == "normal"
    assert item["requester"] == "student"
    assert item["assignee"] == "student"
    assert item["decision"] is None
    assert item["current"]["status"] == "draft"
    assert item["proposed"]["status"] == "approved"
    assert any(line["kind"] == "added" for line in item["diff"])
    assert [entry["action"] for entry in item["audit"]] == ["review.submit"]

    listing = await client.get("/api/review/items", params={"tier": "normal", "status": "pending"})
    assert listing.status_code == 200, listing.text
    assert [row["id"] for row in listing.json()["items"]] == [item["id"]]
    filtered_out = await client.get(
        "/api/review/items", params={"tier": "exam-critical", "status": "pending"}
    )
    assert filtered_out.json()["items"] == []

    decided = await decide_review(
        client,
        headers,
        item["id"],
        "approved",
        reason="Read and verified.",
    )
    assert decided.status_code == 200, decided.text
    result = decided.json()["item"]

    assert result["status"] == "approved"
    assert result["decision"] == "approved"
    assert result["decided_by"] == "student"
    assert result["decided_at"] is not None
    assert result["reason"] == "Read and verified."
    assert result["commit"]
    assert [entry["action"] for entry in result["audit"]] == [
        "review.submit",
        "review.approved",
    ]
    approval_audit = result["audit"][-1]
    assert approval_audit["actor"] == "student"
    assert approval_audit["details"]["reviewer"] == "student"
    assert approval_audit["details"]["decision"] == "approved"
    assert approval_audit["details"]["reason"] == "Read and verified."
    assert approval_audit["details"]["decided_at"]

    page_body = (await client.get(f"/api/wiki/pages/{page['id']}")).json()["page"]
    assert page_body["status"] == "approved"
    assert page_body["reviewed_by"] == "student"
    assert page_body["reviewed_at"] is not None

    history = (await client.get(f"/api/wiki/pages/{page['id']}/history")).json()["items"]
    assert history[0]["commit"] == result["commit"]
    assert history[0]["action"] == "approve"
    assert history[0]["status"] == "approved"

    frontmatter, _ = read_frontmatter(settings.wiki_dir / page["path"])
    assert frontmatter["status"] == "approved"
    assert frontmatter["reviewed_by"] == "student"
    assert "Wiki-Actor: student" in git(settings.wiki_dir, "log", "-1", "--format=%b")


async def test_proposal_to_an_approved_page_never_overwrites_until_approval(
    client: httpx.AsyncClient, login, settings
) -> None:
    headers = await authenticate(client, login)
    page = (
        await create_note(
            client,
            headers,
            title="Protected recursion",
            body="The approved wording.",
        )
    ).json()["page"]
    first = await submit_review(client, headers, kind="wiki_page", target_id=page["id"])
    assert first.status_code == 201, first.text
    approved = await decide_review(
        client, headers, first.json()["item"]["id"], "approved", reason="Baseline."
    )
    assert approved.status_code == 200, approved.text

    proposal = await submit_review(
        client,
        headers,
        kind="wiki_page",
        target_id=page["id"],
        reason="Improve the explanation.",
        proposal={
            "body": "The proposed wording.",
            "tags": ["python", "reviewed"],
        },
    )
    assert proposal.status_code == 201, proposal.text
    item = proposal.json()["item"]
    assert item["current"]["body"] == "The approved wording."
    assert item["proposed"]["body"] == "The proposed wording."
    assert item["proposed"]["tags"] == ["python", "reviewed"]
    assert any(
        line["kind"] == "removed" and line["text"] == "The approved wording."
        for line in item["diff"]
    )
    assert any(
        line["kind"] == "added" and line["text"] == "The proposed wording." for line in item["diff"]
    )
    assert any(
        line["kind"] == "removed" and line["text"] == "tags: python" for line in item["diff"]
    )
    assert any(
        line["kind"] == "added" and line["text"] == "tags: python, reviewed"
        for line in item["diff"]
    )
    assert any(line["text"].startswith("title: Protected recursion") for line in item["diff"])

    unchanged = (await client.get(f"/api/wiki/pages/{page['id']}")).json()["page"]
    assert unchanged["body"] == "The approved wording."
    assert unchanged["status"] == "approved"
    assert unchanged["tags"] == ["python"]

    direct = await client.put(
        f"/api/wiki/pages/{page['id']}",
        json={"body": "A silent overwrite."},
        headers=headers,
    )
    assert direct.status_code == 409
    assert direct.json()["error"]["code"] == "wiki.page_locked"

    accepted = await decide_review(
        client, headers, item["id"], "approved", reason="Better wording."
    )
    assert accepted.status_code == 200, accepted.text
    updated = (await client.get(f"/api/wiki/pages/{page['id']}")).json()["page"]
    assert updated["body"] == "The proposed wording."
    assert updated["tags"] == ["python", "reviewed"]
    assert updated["status"] == "approved"
    assert updated["reviewed_by"] == "student"


async def test_rejection_keeps_the_draft_out_of_canonical_retrieval(
    client: httpx.AsyncClient, login
) -> None:
    headers = await authenticate(client, login)
    page = (
        await create_note(
            client,
            headers,
            title="Rejected recursion",
            body="An unverified claim about recursion.",
        )
    ).json()["page"]
    submitted = await submit_review(client, headers, kind="wiki_page", target_id=page["id"])
    assert submitted.status_code == 201, submitted.text
    item_id = submitted.json()["item"]["id"]

    missing_reason = await decide_review(client, headers, item_id, "rejected")
    assert missing_reason.status_code == 422
    assert missing_reason.json()["error"]["code"] == "review.reason_required"

    rejected = await decide_review(
        client,
        headers,
        item_id,
        "rejected",
        reason="The claim has no evidence.",
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["item"]["status"] == "rejected"

    page_body = (await client.get(f"/api/wiki/pages/{page['id']}")).json()["page"]
    assert page_body["status"] == "draft"

    canonical = await client.get(
        "/api/wiki/pages", params={"status": "approved", "q": "Rejected recursion"}
    )
    assert canonical.json()["items"] == []

    search = await client.get("/api/search", params={"q": "unverified recursion"})
    assert search.status_code == 200, search.text
    draft_matches = [result for result in search.json()["items"] if result.get("id") == page["id"]]
    assert all(result.get("status") != "approved" for result in draft_matches)


async def test_exam_critical_approval_requires_official_or_external_evidence(
    client: httpx.AsyncClient, login, database: Database
) -> None:
    headers = await authenticate(client, login)
    source, _page = await add_source_page(database)

    blocked = await submit_review(
        client,
        headers,
        kind="quiz_item",
        target_id="quiz-exam-critical-1",
        tier="exam-critical",
        title="Exam question on recursion",
        course="ada",
        proposal={"question": "What stops a recursive function?"},
    )
    assert blocked.status_code == 201, blocked.text
    blocked_item = blocked.json()["item"]
    assert blocked_item["evidence"]["required"] is True
    assert blocked_item["evidence"]["satisfied"] is False
    assert blocked_item["evidence"]["block_reason"] == "review.evidence.missing"

    refused = await decide_review(
        client, headers, blocked_item["id"], "approved", reason="Attempt without evidence."
    )
    assert refused.status_code == 409
    error = refused.json()["error"]
    assert error["code"] == "review.evidence_required"
    assert error["details"]["required"] is True
    assert error["details"]["satisfied"] is False
    assert error["details"]["block_reason"] == "review.evidence.missing"
    assert error["details"]["total"] == 0

    evidence = {
        "source_id": str(source.id),
        "page": 1,
        "quote": "Une fonction récursive s'appelle elle-même.",
        "bbox": [0.1, 0.2, 0.8, 0.4],
    }
    supported = await submit_review(
        client,
        headers,
        kind="quiz_item",
        target_id="quiz-exam-critical-2",
        tier="exam-critical",
        title="Exam question on recursion",
        course="ada",
        proposal={
            "question": "What stops a recursive function?",
            "sources": [evidence],
        },
    )
    assert supported.status_code == 201, supported.text
    supported_item = supported.json()["item"]
    assert supported_item["evidence"]["satisfied"] is True
    assert supported_item["evidence"]["official_external"] == 1
    assert supported_item["evidence"]["sources"][0]["kind"] == "slides"

    approved = await decide_review(
        client, headers, supported_item["id"], "approved", reason="Evidence checked."
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["item"]["status"] == "approved"

    not_official = await add_source_page(database, kind="notes")
    notes_only = await submit_review(
        client,
        headers,
        kind="exam_simulation",
        target_id="exam-sim-1",
        tier="exam-critical",
        title="Recursion exam simulation",
        course="ada",
        proposal={
            "sources": [
                {
                    "source_id": str(not_official[0].id),
                    "page": 1,
                    "quote": "Une fonction récursive s'appelle elle-même.",
                    "bbox": [0.1, 0.2, 0.8, 0.4],
                }
            ]
        },
    )
    assert notes_only.status_code == 201, notes_only.text
    notes_item = notes_only.json()["item"]
    assert notes_item["evidence"]["block_reason"] == "review.evidence.not_official"
    refused_notes = await decide_review(
        client, headers, notes_item["id"], "approved", reason="Only notes."
    )
    assert refused_notes.status_code == 409
    assert (
        refused_notes.json()["error"]["details"]["block_reason"] == "review.evidence.not_official"
    )


async def test_direct_approval_cannot_bypass_the_exam_critical_evidence_gate(
    client: httpx.AsyncClient, login, app, database: Database
) -> None:
    headers = await authenticate(client, login)

    async with app.state.db.session() as session:
        page, _lint, _commit = await app.state.wiki.create_draft_page(
            session,
            actor="atlas",
            course="ada",
            page_type="concept",
            title="Exam critical recursion",
            body="A recursive function must reach a base case.",
            origin="ai",
            ai_generated=True,
            exam_critical=True,
        )

    blocked = await client.post(f"/api/wiki/pages/{page.id}/approve", headers=headers)
    assert blocked.status_code == 409, blocked.text
    error = blocked.json()["error"]
    assert error["code"] == "review.evidence_required"
    assert error["details"]["block_reason"] == "review.evidence.missing"
    assert (await client.get(f"/api/wiki/pages/{page.id}")).json()["page"]["status"] == "draft"

    source, _source_page = await add_source_page(database)
    evidence = {
        "source_id": str(source.id),
        "page": 1,
        "quote": "Une fonction récursive s'appelle elle-même.",
        "bbox": [0.1, 0.2, 0.8, 0.4],
    }
    async with app.state.db.session() as session:
        supported, _lint, _commit = await app.state.wiki.create_draft_page(
            session,
            actor="atlas",
            course="ada",
            page_type="concept",
            title="Supported exam critical recursion",
            body="A recursive function must reach a base case.",
            origin="ai",
            ai_generated=True,
            sources=[evidence],
            exam_critical=True,
        )

    approved = await client.post(f"/api/wiki/pages/{supported.id}/approve", headers=headers)
    assert approved.status_code == 200, approved.text
    assert approved.json()["page"]["status"] == "approved"
    assert approved.json()["page"]["reviewed_by"] == "student"
    assert approved.json()["commit"]


async def test_seeded_draft_can_be_approved_end_to_end(
    client: httpx.AsyncClient, login, settings
) -> None:
    headers = await authenticate(client, login)

    seeded = await client.post("/api/review/seed", json={}, headers=headers)
    assert seeded.status_code == 201, seeded.text
    item = seeded.json()["item"]
    assert item["kind"] == "wiki_page"
    assert item["status"] == "pending"
    assert item["tier"] == "normal"
    assert item["title"] == "Review queue demo"
    assert item["current"]["status"] == "draft"
    assert any(line["kind"] == "added" for line in item["diff"])

    repeated = await client.post("/api/review/seed", json={}, headers=headers)
    assert repeated.status_code == 201, repeated.text
    assert repeated.json()["item"]["id"] == item["id"]

    approved = await decide_review(client, headers, item["id"], "approved", reason="Demo approved.")
    assert approved.status_code == 200, approved.text
    result = approved.json()["item"]
    assert result["status"] == "approved"
    assert result["commit"]

    page = (await client.get(f"/api/wiki/pages/{item['target_id']}")).json()["page"]
    assert page["status"] == "approved"
    assert page["reviewed_by"] == "student"
    assert page["ai_generated"] is True
    assert page["origin"] == "ai"

    log = git(settings.wiki_dir, "show", "--stat", "--format=%s", result["commit"])
    assert item["target_id"] in log


async def test_exam_critical_pages_keep_the_gate_when_submitted_as_normal(
    client: httpx.AsyncClient, login, app
) -> None:
    headers = await authenticate(client, login)

    async with app.state.db.session() as session:
        page, _lint, _commit = await app.state.wiki.create_draft_page(
            session,
            actor="atlas",
            course="ada",
            page_type="concept",
            title="Exam critical submission",
            body="A recursive function must reach a base case.",
            origin="ai",
            ai_generated=True,
            exam_critical=True,
        )

    submitted = await submit_review(
        client,
        headers,
        kind="wiki_page",
        target_id=page.id,
        tier="normal",
    )
    assert submitted.status_code == 201, submitted.text
    item = submitted.json()["item"]
    assert item["tier"] == "exam-critical"
    assert item["evidence"]["required"] is True
    assert item["evidence"]["satisfied"] is False
    assert item["evidence"]["block_message"] == "No evidence records were supplied."

    refused = await decide_review(
        client, headers, item["id"], "approved", reason="No evidence yet."
    )
    assert refused.status_code == 409, refused.text
    assert refused.json()["error"]["code"] == "review.evidence_required"
    assert (await client.get(f"/api/wiki/pages/{page.id}")).json()["page"]["status"] == "draft"


async def test_requesting_changes_requires_a_reason_and_keeps_the_page_untouched(
    client: httpx.AsyncClient, login
) -> None:
    headers = await authenticate(client, login)
    page = (
        await create_note(
            client,
            headers,
            title="Changes requested recursion",
            body="An unfinished explanation.",
        )
    ).json()["page"]
    submitted = await submit_review(client, headers, kind="wiki_page", target_id=page["id"])
    assert submitted.status_code == 201, submitted.text
    item_id = submitted.json()["item"]["id"]

    missing_reason = await decide_review(client, headers, item_id, "changes_requested")
    assert missing_reason.status_code == 422
    assert missing_reason.json()["error"]["code"] == "review.reason_required"

    requested = await decide_review(
        client,
        headers,
        item_id,
        "changes_requested",
        reason="Add a worked example.",
    )
    assert requested.status_code == 200, requested.text
    item = requested.json()["item"]
    assert item["status"] == "changes_requested"
    assert item["decision"] == "changes_requested"
    assert item["reason"] == "Add a worked example."
    assert [entry["action"] for entry in item["audit"]] == [
        "review.submit",
        "review.changes_requested",
    ]

    unchanged = (await client.get(f"/api/wiki/pages/{page['id']}")).json()["page"]
    assert unchanged["status"] == "draft"
    assert unchanged["body"] == "An unfinished explanation."


async def test_review_rejects_withdrawn_and_deprecated_pages_with_distinct_codes(
    client: httpx.AsyncClient, login, settings
) -> None:
    headers = await authenticate(client, login)

    async def note_with_status(title: str, status: str) -> dict:
        page = (
            await create_note(
                client,
                headers,
                title=title,
                body="Page body.",
            )
        ).json()["page"]
        path = settings.wiki_dir / page["path"]
        frontmatter, body = read_frontmatter(path)
        frontmatter["status"] = status
        path.write_text(
            "---\n"
            + yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True)
            + "---\n\n"
            + body
            + "\n",
            encoding="utf-8",
        )
        return page

    withdrawn = await note_with_status("Withdrawn review target", "withdrawn")
    refused_withdrawn = await submit_review(
        client,
        headers,
        kind="wiki_page",
        target_id=withdrawn["id"],
    )
    assert refused_withdrawn.status_code == 409
    assert refused_withdrawn.json()["error"]["code"] == "review.page_withdrawn"

    deprecated = await note_with_status("Deprecated review target", "deprecated")
    refused_deprecated = await submit_review(
        client,
        headers,
        kind="wiki_page",
        target_id=deprecated["id"],
    )
    assert refused_deprecated.status_code == 409
    assert refused_deprecated.json()["error"]["code"] == "review.page_deprecated"
