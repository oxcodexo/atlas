"""MCP write contract tests: scoped drafts, proposals, review, audit, and Git."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import select

from atlas.db import Database
from atlas.models import AuditLog, ReviewItem, Source
from atlas.scopes import COURSE_CODES
from tests.test_mcp import (
    error_payload,
    issue_token,
    mcp_session,
    post_jsonrpc,
    seed_source,
    seed_wiki_page,
    sync_wiki,
)
from tests.test_review import add_source_page
from tests.test_wiki import git


async def call_tool(session: Any, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    result = await session.call_tool(name, arguments)
    assert result.is_error is False, error_payload(result)
    return cast(dict[str, Any], result.structured_content)


async def submit_draft_for_review(
    app: Any,
    database: Database,
    *,
    slug: str,
    title: str,
) -> tuple[str, str]:
    page_id = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug=slug,
        title=title,
        body="A draft awaiting a human decision.",
        status="draft",
    )
    await sync_wiki(app, database)
    token = await issue_token(database, "ada")
    async with mcp_session(app, "ada", token) as session:
        submitted = await call_tool(
            session,
            "review_submit",
            {"kind": "wiki_page", "target_id": page_id, "reason": "Ready for review."},
        )
    return cast(str, submitted["review_item"]["id"]), page_id


async def test_wiki_apply_creates_and_updates_a_draft_with_git_history_and_audit(
    app: Any, database: Database, settings: Any
) -> None:
    token = await issue_token(database, "ada")
    async with mcp_session(app, "ada", token) as session:
        created = await call_tool(
            session,
            "wiki_apply",
            {
                "type": "concept",
                "title": "Agent recursion",
                "body": "Recursion needs a base case.",
                "origin": "ai",
                "ai_generated": True,
                "concepts": ["ada.concept.recursion"],
                "tags": ["recursion"],
            },
        )

    assert created["action"] == "created"
    assert created["actor"] == "ada"
    assert created["commit"]
    page = created["page"]
    page_id = page["id"]
    assert page["id"] == "ada.concept.agent-recursion"
    assert page["course"] == "ada"
    assert page["type"] == "concept"
    assert page["status"] == "draft"
    assert page["origin"] == "ai"
    assert page["ai_generated"] is True
    assert page["body"] == "Recursion needs a base case."

    first_commit = git(settings.wiki_dir, "log", "-1", "--format=%H%n%s%n%b")
    assert page_id in first_commit
    assert "[draft]" in first_commit
    assert "by ada" in first_commit
    assert "Wiki-Actor: ada" in first_commit

    async with mcp_session(app, "ada", token) as session:
        updated = await call_tool(
            session,
            "wiki_apply",
            {
                "page_id": page_id,
                "body": "Recursion needs a base case and progress toward it.",
                "tags": ["recursion", "draft"],
            },
        )

    assert updated["action"] == "updated"
    assert updated["commit"]
    assert updated["commit"] != created["commit"]
    assert updated["page"]["id"] == page_id
    assert updated["page"]["status"] == "draft"
    assert updated["page"]["body"] == ("Recursion needs a base case and progress toward it.")

    history = git(
        settings.wiki_dir,
        "log",
        "--format=%s",
        "--",
        updated["page"]["path"],
    ).splitlines()
    assert len(history) == 2
    assert all(page_id in subject for subject in history)

    async with database.session() as db:
        audits = list(
            await db.scalars(
                select(AuditLog)
                .where(
                    AuditLog.action == "mcp.wiki_apply",
                    AuditLog.target_type == "wiki_page",
                    AuditLog.target_id == page_id,
                )
                .order_by(AuditLog.id)
            )
        )
    assert [row.actor for row in audits] == ["ada", "ada"]
    assert [row.details["action"] for row in audits] == ["created", "updated"]
    assert [row.details["status"] for row in audits] == ["draft", "draft"]
    assert {row.details["scope"] for row in audits} == {"ada"}
    assert audits[0].details["commit"] == created["commit"]
    assert audits[1].details["commit"] == updated["commit"]


async def test_wiki_apply_scope_is_confined_to_the_tutor_course_and_atlas_syntheses(
    app: Any, database: Database
) -> None:
    euler_draft = seed_wiki_page(
        app,
        course="euler",
        page_type="concept",
        slug="euler-draft",
        title="Euler draft",
        body="Euler draft body.",
        status="draft",
    )
    ada_draft = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="ada-draft",
        title="Ada draft",
        body="Ada draft body.",
        status="draft",
    )
    await sync_wiki(app, database)

    ada_token = await issue_token(database, "ada")
    async with mcp_session(app, "ada", ada_token) as session:
        cross_create = await session.call_tool(
            "wiki_apply",
            {
                "course": "euler",
                "type": "concept",
                "title": "Cross-course draft",
                "body": "Should not be written.",
            },
        )
        create_error = error_payload(cross_create)
        assert create_error["code"] == "mcp.forbidden_scope"
        assert create_error["details"] == {
            "scope": "ada",
            "action": "wiki_apply",
            "course": "euler",
        }

        cross_update = await session.call_tool(
            "wiki_apply",
            {"page_id": euler_draft, "body": "Cross-course overwrite."},
        )
        update_error = error_payload(cross_update)
        assert update_error["code"] == "mcp.forbidden_scope"
        assert update_error["details"] == {
            "scope": "ada",
            "action": "wiki_apply",
            "page_id": euler_draft,
            "course": "euler",
        }

    atlas_token = await issue_token(database, "atlas")
    async with mcp_session(app, "atlas", atlas_token) as session:
        synthesis = await call_tool(
            session,
            "wiki_apply",
            {
                "course": "euler",
                "type": "synthesis",
                "title": "Cross-course synthesis",
                "body": "A manager-level synthesis.",
            },
        )
        assert synthesis["page"]["course"] == "euler"
        assert synthesis["page"]["type"] == "synthesis"
        assert synthesis["page"]["status"] == "draft"

        updated = await call_tool(
            session,
            "wiki_apply",
            {
                "page_id": synthesis["page"]["id"],
                "body": "A revised manager-level synthesis.",
            },
        )
        assert updated["action"] == "updated"
        assert updated["page"]["body"] == "A revised manager-level synthesis."

        concept_create = await session.call_tool(
            "wiki_apply",
            {
                "course": "ada",
                "type": "concept",
                "title": "ATLAS concept",
                "body": "ATLAS cannot write concepts.",
            },
        )
        concept_error = error_payload(concept_create)
        assert concept_error["code"] == "mcp.forbidden_scope"
        assert concept_error["details"]["page_type"] == "concept"

        concept_update = await session.call_tool(
            "wiki_apply",
            {"page_id": ada_draft, "body": "ATLAS cannot update concepts."},
        )
        update_concept_error = error_payload(concept_update)
        assert update_concept_error["code"] == "mcp.forbidden_scope"
        assert update_concept_error["details"]["page_id"] == ada_draft

    async with mcp_session(app, "ada", ada_token) as session:
        untouched = await call_tool(session, "wiki_get", {"page_id": euler_draft})
    assert untouched["body"] == "Euler draft body."


async def test_wiki_propose_returns_a_diff_and_review_item_without_changing_the_page(
    app: Any, database: Database, settings: Any
) -> None:
    page_id = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="recursion-proposal",
        title="Recursion proposal",
        body="The approved wording.",
        status="approved",
    )
    await sync_wiki(app, database)
    baseline = app.state.wiki.repository.commit(
        actor="student",
        action="create",
        page_id=page_id,
        status="approved",
    )
    assert baseline
    before_count = git(settings.wiki_dir, "rev-list", "--count", "HEAD").strip()

    token = await issue_token(database, "ada")
    async with mcp_session(app, "ada", token) as session:
        result = await call_tool(
            session,
            "wiki_propose",
            {
                "page_id": page_id,
                "body": "The proposed wording.",
                "tags": ["python", "reviewed"],
                "reason": "Improve the explanation.",
            },
        )

    assert result["actor"] == "ada"
    assert result["page_id"] == page_id
    item = result["review_item"]
    assert item["status"] == "pending"
    assert item["kind"] == "wiki_page"
    assert item["target_id"] == page_id
    assert item["course"] == "ada"
    assert item["tier"] == "normal"
    assert item["requester"] == "ada"
    assert item["assignee"] == "ada"
    assert item["reason"] == "Improve the explanation."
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
        line["kind"] == "added" and line["text"] == "tags: python, reviewed"
        for line in item["diff"]
    )

    async with mcp_session(app, "ada", token) as session:
        current = await call_tool(session, "wiki_get", {"page_id": page_id})
    assert current["body"] == "The approved wording."
    assert current["status"] == "approved"
    assert current["tags"] == []

    after_count = git(settings.wiki_dir, "rev-list", "--count", "HEAD").strip()
    assert after_count == before_count

    async with database.session() as db:
        stored = await db.scalar(select(ReviewItem).where(ReviewItem.target_id == page_id))
        assert stored is not None
        audits = list(
            await db.scalars(
                select(AuditLog)
                .where(AuditLog.target_id.in_([page_id, str(stored.id)]))
                .order_by(AuditLog.id)
            )
        )
    assert stored.status == "pending"
    assert stored.proposed_content == {
        "body": "The proposed wording.",
        "tags": ["python", "reviewed"],
    }
    actions = {(row.action, row.actor) for row in audits}
    assert ("mcp.wiki_propose", "ada") in actions
    assert ("review.submit", "ada") in actions


async def test_wiki_propose_requires_an_approved_page(app: Any, database: Database) -> None:
    draft_id = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="proposal-draft",
        title="Proposal draft",
        body="Still a draft.",
        status="draft",
    )
    await sync_wiki(app, database)

    token = await issue_token(database, "ada")
    async with mcp_session(app, "ada", token) as session:
        result = await session.call_tool(
            "wiki_propose",
            {"page_id": draft_id, "body": "A proposal for a draft."},
        )
        error = error_payload(result)

    assert error["code"] == "mcp.conflict"
    assert error["details"] == {"page_id": draft_id, "status": "draft"}


async def test_review_submit_creates_a_tiered_item_and_review_status_respects_scope(
    app: Any, database: Database
) -> None:
    euler_page = seed_wiki_page(
        app,
        course="euler",
        page_type="concept",
        slug="euler-review-target",
        title="Euler review target",
        body="Euler approved body.",
        status="approved",
    )
    ada_synthesis = seed_wiki_page(
        app,
        course="ada",
        page_type="synthesis",
        slug="ada-synthesis",
        title="Ada synthesis",
        body="An approved synthesis.",
        status="approved",
    )
    ada_concept = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="ada-review-target",
        title="Ada review target",
        body="Ada approved body.",
        status="approved",
    )
    await sync_wiki(app, database)

    ada_token = await issue_token(database, "ada")
    async with mcp_session(app, "ada", ada_token) as session:
        cross_course = await session.call_tool(
            "review_submit",
            {
                "kind": "quiz_item",
                "target_id": "euler-quiz-1",
                "title": "Cross-course quiz",
                "course": "euler",
                "proposal": {"question": "Should not be allowed."},
            },
        )
        cross_error = error_payload(cross_course)
        assert cross_error["code"] == "mcp.forbidden_scope"
        assert cross_error["details"] == {
            "scope": "ada",
            "course": "euler",
            "action": "review_submit",
        }

        cross_page = await session.call_tool(
            "review_submit",
            {"kind": "wiki_page", "target_id": euler_page},
        )
        cross_page_error = error_payload(cross_page)
        assert cross_page_error["code"] == "mcp.forbidden_scope"
        assert cross_page_error["details"]["page_id"] == euler_page

        submitted = await call_tool(
            session,
            "review_submit",
            {
                "kind": "quiz_item",
                "target_id": "ada-quiz-1",
                "tier": "exam-critical",
                "title": "Exam question on recursion",
                "reason": "Check the answer key.",
                "proposal": {"question": "What stops a recursive function?"},
            },
        )
        quiz_item = submitted["review_item"]
        assert quiz_item["status"] == "pending"
        assert quiz_item["tier"] == "exam-critical"
        assert quiz_item["course"] == "ada"
        assert quiz_item["requester"] == "ada"
        assert quiz_item["assignee"] == "ada"
        assert quiz_item["reason"] == "Check the answer key."
        assert quiz_item["evidence"]["required"] is True
        assert quiz_item["audit"][-1]["action"] == "review.submit"

        status = await call_tool(
            session,
            "review_status",
            {"review_item_id": quiz_item["id"]},
        )
        assert [item["id"] for item in status["items"]] == [quiz_item["id"]]
        assert status["items"][0]["status"] == "pending"
        assert status["items"][0]["tier"] == "exam-critical"

        listing = await call_tool(
            session,
            "review_status",
            {"status": "pending"},
        )
        assert [item["id"] for item in listing["items"]] == [quiz_item["id"]]

    euler_token = await issue_token(database, "euler")
    async with mcp_session(app, "euler", euler_token) as session:
        hidden = await session.call_tool(
            "review_status",
            {"review_item_id": quiz_item["id"]},
        )
        hidden_error = error_payload(hidden)
        assert hidden_error["code"] == "mcp.forbidden_scope"
        assert hidden_error["details"] == {"scope": "euler", "course": "ada"}

        own_listing = await call_tool(session, "review_status", {})
        assert own_listing["items"] == []

    atlas_token = await issue_token(database, "atlas")
    async with mcp_session(app, "atlas", atlas_token) as session:
        non_wiki = await session.call_tool(
            "review_submit",
            {
                "kind": "quiz_item",
                "target_id": "atlas-quiz-1",
                "title": "ATLAS quiz",
                "course": "ada",
            },
        )
        assert error_payload(non_wiki)["code"] == "mcp.forbidden_scope"

        synthesis_submit = await call_tool(
            session,
            "review_submit",
            {
                "kind": "wiki_page",
                "target_id": ada_synthesis,
                "reason": "Manager review.",
                "proposal": {"body": "A manager-proposed synthesis."},
            },
        )
        synthesis_item = synthesis_submit["review_item"]
        assert synthesis_item["status"] == "pending"
        assert synthesis_item["course"] == "ada"
        assert synthesis_item["requester"] == "atlas"

        concept_submit = await session.call_tool(
            "review_submit",
            {"kind": "wiki_page", "target_id": ada_concept},
        )
        assert error_payload(concept_submit)["code"] == "mcp.forbidden_scope"

        all_items = await call_tool(session, "review_status", {})
        assert {item["id"] for item in all_items["items"]} == {
            quiz_item["id"],
            synthesis_item["id"],
        }

    async with database.session() as db:
        audits = list(
            await db.scalars(
                select(AuditLog).where(AuditLog.action == "mcp.review_submit").order_by(AuditLog.id)
            )
        )
    assert {row.actor for row in audits} == {"ada", "atlas"}
    assert {row.details["scope"] for row in audits} == {"ada", "atlas"}


async def test_review_decide_approves_from_the_atlas_token_and_audits_the_decision(
    app: Any, database: Database, settings: Any
) -> None:
    item_id, page_id = await submit_draft_for_review(
        app,
        database,
        slug="review-decide-approve",
        title="Review decide approval",
    )

    atlas_token = await issue_token(database, "atlas")
    async with mcp_session(app, "atlas", atlas_token) as session:
        read = await call_tool(session, "review_status", {"review_item_id": item_id})
        assert read["items"][0]["approvals_url"] == f"{settings.public_base_url}/system/approvals"

        decided = await call_tool(
            session,
            "review_decide",
            {
                "review_item_id": item_id,
                "decision": "approved",
                "reason": "Read the diff and evidence.",
            },
        )

    assert decided["actor"] == "atlas"
    assert decided["decision"] == "approved"
    assert decided["commit"]
    item = decided["review_item"]
    assert item["id"] == item_id
    assert item["status"] == "approved"
    assert item["decided_by"] == "atlas"
    assert item["decided_at"] is not None
    assert item["reason"] == "Read the diff and evidence."
    actions = [entry["action"] for entry in item["audit"]]
    assert actions[-3:] == ["mcp.review_submit", "review.approved", "mcp.review_decide"]
    approval = next(entry for entry in item["audit"] if entry["action"] == "review.approved")
    assert approval["actor"] == "atlas"
    assert approval["details"]["decision"] == "approved"
    assert approval["details"]["reviewer"] == "atlas"
    assert approval["details"]["reason"] == "Read the diff and evidence."
    assert approval["details"]["decided_at"]
    tool_decision = item["audit"][-1]
    assert tool_decision["actor"] == "atlas"
    assert tool_decision["details"]["decision"] == "approved"
    assert tool_decision["details"]["reason"] == "Read the diff and evidence."
    assert tool_decision["details"]["commit"] == decided["commit"]

    approved = app.state.wiki.repository.find(page_id)
    assert approved.status == "approved"

    async with database.session() as db:
        decision_audits = list(
            await db.scalars(select(AuditLog).where(AuditLog.action == "mcp.review_decide"))
        )
        tool_calls = list(
            await db.scalars(
                select(AuditLog)
                .where(
                    AuditLog.action == "mcp.tool_call",
                    AuditLog.target_id == "review_decide",
                )
                .order_by(AuditLog.id)
            )
        )
    assert len(decision_audits) == 1
    assert decision_audits[0].actor == "atlas"
    assert decision_audits[0].details["scope"] == "atlas"
    assert decision_audits[0].details["review_item_id"] == item_id
    assert decision_audits[0].details["decision"] == "approved"
    assert decision_audits[0].details["reason"] == "Read the diff and evidence."
    assert tool_calls and tool_calls[-1].details["status"] == "ok"


async def test_review_decide_requires_a_reason_for_reject_and_changes_requested(
    app: Any, database: Database
) -> None:
    item_id, page_id = await submit_draft_for_review(
        app,
        database,
        slug="review-decide-changes",
        title="Review decide changes",
    )
    atlas_token = await issue_token(database, "atlas")

    async with mcp_session(app, "atlas", atlas_token) as session:
        for decision in ("rejected", "changes_requested"):
            refused = await session.call_tool(
                "review_decide",
                {"review_item_id": item_id, "decision": decision},
            )
            error = error_payload(refused)
            assert error["code"] == "mcp.validation_error"
            assert error["details"]["review_error"] == "review.reason_required"
            assert error["details"]["decision"] == decision

        changed = await call_tool(
            session,
            "review_decide",
            {
                "review_item_id": item_id,
                "decision": "changes_requested",
                "reason": "Add a worked example.",
            },
        )

    assert changed["decision"] == "changes_requested"
    item = changed["review_item"]
    assert item["status"] == "changes_requested"
    assert item["decided_by"] == "atlas"
    assert item["reason"] == "Add a worked example."
    changed_audit = next(
        entry for entry in item["audit"] if entry["action"] == "review.changes_requested"
    )
    assert changed_audit["details"]["reason"] == "Add a worked example."
    assert app.state.wiki.repository.find(page_id).status == "draft"
    assert changed["commit"] is None

    rejected_item, _ = await submit_draft_for_review(
        app,
        database,
        slug="review-decide-reject",
        title="Review decide reject",
    )
    atlas_token = await issue_token(database, "atlas")
    async with mcp_session(app, "atlas", atlas_token) as session:
        rejected = await call_tool(
            session,
            "review_decide",
            {
                "review_item_id": rejected_item,
                "decision": "rejected",
                "reason": "The claim has no evidence.",
            },
        )
    assert rejected["review_item"]["status"] == "rejected"
    rejected_audit = next(
        entry for entry in rejected["review_item"]["audit"] if entry["action"] == "review.rejected"
    )
    assert rejected_audit["details"]["reason"] == "The claim has no evidence."


async def test_review_decide_blocks_approval_until_the_evidence_gate_is_satisfied(
    app: Any, database: Database
) -> None:
    source, _page = await add_source_page(database)
    ada_token = await issue_token(database, "ada")
    async with mcp_session(app, "ada", ada_token) as session:
        blocked = await call_tool(
            session,
            "review_submit",
            {
                "kind": "quiz_item",
                "target_id": "ada-exam-quiz-1",
                "tier": "exam-critical",
                "title": "Exam question on recursion",
                "proposal": {"question": "What stops a recursive function?"},
            },
        )
        blocked_item = blocked["review_item"]["id"]
        evidence = {
            "source_id": str(source.id),
            "page": 1,
            "quote": "Une fonction récursive s'appelle elle-même.",
            "bbox": [0.1, 0.2, 0.8, 0.4],
        }
        supported = await call_tool(
            session,
            "review_submit",
            {
                "kind": "quiz_item",
                "target_id": "ada-exam-quiz-2",
                "tier": "exam-critical",
                "title": "Exam question with evidence",
                "proposal": {
                    "question": "What stops a recursive function?",
                    "sources": [evidence],
                },
            },
        )
        supported_item = supported["review_item"]["id"]

    atlas_token = await issue_token(database, "atlas")
    async with mcp_session(app, "atlas", atlas_token) as session:
        refused = await session.call_tool(
            "review_decide",
            {
                "review_item_id": blocked_item,
                "decision": "approved",
                "reason": "Attempt without evidence.",
            },
        )
        error = error_payload(refused)
        assert error["code"] == "mcp.conflict"
        assert error["details"]["review_error"] == "review.evidence_required"
        assert error["details"]["block_reason"] == "review.evidence.missing"
        assert error["details"]["satisfied"] is False

        pending = await call_tool(session, "review_status", {"review_item_id": blocked_item})
        assert pending["items"][0]["status"] == "pending"

        approved = await call_tool(
            session,
            "review_decide",
            {
                "review_item_id": supported_item,
                "decision": "approved",
                "reason": "Evidence checked.",
            },
        )

    assert approved["review_item"]["status"] == "approved"
    assert approved["review_item"]["evidence"]["official_external"] == 1


async def test_review_decide_rejects_tutor_tokens_even_through_the_atlas_prefix(
    app: Any, database: Database
) -> None:
    item_id, _page_id = await submit_draft_for_review(
        app,
        database,
        slug="review-decide-tutor",
        title="Review decide tutor",
    )
    ada_token = await issue_token(database, "ada")

    async with mcp_session(app, "ada", ada_token) as session:
        refused = await session.call_tool(
            "review_decide",
            {
                "review_item_id": item_id,
                "decision": "approved",
                "reason": "A tutor must not decide.",
            },
        )
        error = error_payload(refused)
        assert error["code"] == "mcp.forbidden_scope"
        assert error["details"] == {"scope": "ada", "action": "review_decide"}

    borrowed = await post_jsonrpc(app, "/mcp/atlas", token=ada_token)
    assert borrowed.status_code == 403
    assert borrowed.json()["error"]["code"] == "mcp.forbidden_scope"

    atlas_token = await issue_token(database, "atlas")
    unknown = await post_jsonrpc(app, "/mcp/unknown", token=atlas_token)
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "mcp.not_found"

    async with mcp_session(app, "atlas", atlas_token) as session:
        pending = await call_tool(session, "review_status", {"review_item_id": item_id})
    assert pending["items"][0]["status"] == "pending"


async def test_review_and_proposal_isolation_covers_every_course_pair(
    app: Any, database: Database
) -> None:
    pages: dict[str, str] = {}
    for course in COURSE_CODES:
        pages[course] = seed_wiki_page(
            app,
            course=course,
            page_type="concept",
            slug=f"review-isolation-{course}",
            title=f"{course.upper()} review isolation",
            body=f"Approved {course.upper()} body.",
            status="approved",
        )
    await sync_wiki(app, database)

    review_items: dict[str, str] = {}
    for course in COURSE_CODES:
        token = await issue_token(database, course)
        async with mcp_session(app, course, token) as session:
            submitted = await call_tool(
                session,
                "review_submit",
                {
                    "kind": "quiz_item",
                    "target_id": f"{course}-isolation-quiz",
                    "title": f"{course.upper()} isolation quiz",
                    "proposal": {"question": "Isolation check."},
                },
            )
            review_items[course] = submitted["review_item"]["id"]

    for caller in COURSE_CODES:
        token = await issue_token(database, caller)
        async with mcp_session(app, caller, token) as session:
            own = await call_tool(
                session, "review_status", {"review_item_id": review_items[caller]}
            )
            assert [item["id"] for item in own["items"]] == [review_items[caller]]
            for other in COURSE_CODES:
                if other == caller:
                    continue
                hidden = await session.call_tool(
                    "review_status", {"review_item_id": review_items[other]}
                )
                assert error_payload(hidden)["code"] == "mcp.forbidden_scope"

                cross_submit = await session.call_tool(
                    "review_submit", {"kind": "wiki_page", "target_id": pages[other]}
                )
                assert error_payload(cross_submit)["code"] == "mcp.forbidden_scope"

                cross_propose = await session.call_tool(
                    "wiki_propose",
                    {"page_id": pages[other], "body": "Cross-course proposal."},
                )
                assert error_payload(cross_propose)["code"] == "mcp.forbidden_scope"


async def test_wiki_propose_scope_allows_tutor_own_course_and_atlas_syntheses_only(
    app: Any, database: Database
) -> None:
    euler_synthesis = seed_wiki_page(
        app,
        course="euler",
        page_type="synthesis",
        slug="euler-synthesis",
        title="Euler synthesis",
        body="Euler approved synthesis.",
        status="approved",
    )
    ada_synthesis = seed_wiki_page(
        app,
        course="ada",
        page_type="synthesis",
        slug="ada-synthesis",
        title="Ada synthesis",
        body="Ada approved synthesis.",
        status="approved",
    )
    ada_concept = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="ada-concept",
        title="Ada concept",
        body="Ada approved concept.",
        status="approved",
    )
    await sync_wiki(app, database)

    ada_token = await issue_token(database, "ada")
    async with mcp_session(app, "ada", ada_token) as session:
        cross = await session.call_tool(
            "wiki_propose",
            {"page_id": euler_synthesis, "body": "Cross-course proposal."},
        )
        cross_error = error_payload(cross)
        assert cross_error["code"] == "mcp.forbidden_scope"
        assert cross_error["details"] == {
            "scope": "ada",
            "action": "wiki_propose",
            "page_id": euler_synthesis,
            "course": "euler",
        }

    atlas_token = await issue_token(database, "atlas")
    async with mcp_session(app, "atlas", atlas_token) as session:
        concept = await session.call_tool(
            "wiki_propose",
            {"page_id": ada_concept, "body": "ATLAS concept proposal."},
        )
        concept_error = error_payload(concept)
        assert concept_error["code"] == "mcp.forbidden_scope"
        assert concept_error["details"]["page_type"] == "concept"

        synthesis = await call_tool(
            session,
            "wiki_propose",
            {"page_id": ada_synthesis, "body": "An ATLAS proposal."},
        )
        assert synthesis["review_item"]["status"] == "pending"
        assert synthesis["review_item"]["target_id"] == ada_synthesis

    euler_token = await issue_token(database, "euler")
    async with mcp_session(app, "euler", euler_token) as session:
        own = await call_tool(
            session,
            "wiki_propose",
            {"page_id": euler_synthesis, "body": "An Euler proposal."},
        )
        assert own["review_item"]["course"] == "euler"
        assert own["review_item"]["target_id"] == euler_synthesis


async def test_mcp_write_errors_have_stable_shapes(app: Any, database: Database) -> None:
    approved = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="error-target",
        title="Error target",
        body="Approved body.",
        status="approved",
    )
    draft = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="error-draft",
        title="Error draft",
        body="Draft body.",
        status="draft",
    )
    await sync_wiki(app, database)
    token = await issue_token(database, "ada")

    async with mcp_session(app, "ada", token) as session:
        missing = await session.call_tool(
            "wiki_apply",
            {"course": "ada", "title": "Missing type"},
        )
        missing_error = error_payload(missing)
        assert missing_error["code"] == "mcp.validation_error"
        assert {error["loc"][0] for error in missing_error["details"]["errors"]} == {
            "type",
        }

        source_type = await session.call_tool(
            "wiki_apply",
            {
                "course": "ada",
                "type": "source",
                "title": "Source pages are owned by ingestion",
                "body": "Should not be accepted.",
            },
        )
        source_error = error_payload(source_type)
        assert source_error["code"] == "mcp.validation_error"
        assert source_error["details"]["errors"][0]["loc"] == ["type"]

        unknown_update = await session.call_tool(
            "wiki_apply",
            {"page_id": "ada.concept.missing", "body": "Missing page."},
        )
        assert error_payload(unknown_update)["code"] == "mcp.not_found"

        type_change = await session.call_tool(
            "wiki_apply",
            {"page_id": draft, "type": "synthesis", "body": "Type change."},
        )
        type_change_error = error_payload(type_change)
        assert type_change_error["code"] == "mcp.validation_error"
        assert type_change_error["details"]["errors"][0]["loc"] == ["type"]

        no_change = await session.call_tool(
            "wiki_propose",
            {"page_id": approved},
        )
        no_change_error = error_payload(no_change)
        assert no_change_error["code"] == "mcp.validation_error"
        assert no_change_error["details"]["errors"][0]["loc"] == ["page_id"]

        unknown_submit = await session.call_tool(
            "review_submit",
            {"kind": "wiki_page", "target_id": "ada.concept.missing"},
        )
        assert error_payload(unknown_submit)["code"] == "mcp.not_found"

        first = await call_tool(
            session,
            "review_submit",
            {
                "kind": "quiz_item",
                "target_id": "ada-quiz-duplicate",
                "title": "Quiz",
                "course": "ada",
                "proposal": {"question": "What is recursion?"},
            },
        )
        assert first["review_item"]["status"] == "pending"
        duplicate = await session.call_tool(
            "review_submit",
            {
                "kind": "quiz_item",
                "target_id": "ada-quiz-duplicate",
                "title": "Quiz",
                "course": "ada",
                "proposal": {"question": "What is recursion?"},
            },
        )
        duplicate_error = error_payload(duplicate)
        assert duplicate_error["code"] == "mcp.conflict"
        assert duplicate_error["details"]["kind"] == "quiz_item"


async def test_mcp_proposals_and_review_items_strip_citations_to_trashed_sources(
    app: Any, database: Database
) -> None:
    source_id, _ = await seed_source(
        database,
        course="ada",
        sensitivity="course",
        title="Ada slides",
        text="Recursion evidence.",
    )
    async with database.session() as session:
        source = await session.get(Source, uuid.UUID(source_id))
        assert source is not None
        source.trashed_at = datetime.now(UTC)
        await session.commit()
    sources = [
        {
            "source_id": source_id,
            "page": 1,
            "quote": "Recursion evidence.",
            "bbox": [0.1, 0.1, 0.9, 0.2],
        }
    ]
    proposal_page = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="proposal-trashed-evidence",
        title="Proposal trashed evidence",
        body="Original body.",
        status="approved",
        sources=sources,
    )
    submit_page = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="review-trashed-evidence",
        title="Review trashed evidence",
        body="Original body.",
        status="approved",
        sources=sources,
    )
    await sync_wiki(app, database)

    token = await issue_token(database, "ada")
    async with mcp_session(app, "ada", token) as session:
        proposed = await call_tool(
            session,
            "wiki_propose",
            {
                "page_id": proposal_page,
                "body": "Updated body.",
                "reason": "Update the explanation.",
            },
        )
        proposed_item = proposed["review_item"]
        assert source_id not in json.dumps(proposed)
        assert proposed_item["current"]["sources"] == []
        assert proposed_item["proposed"]["sources"] == []
        assert all(source_id not in line["text"] for line in proposed_item["diff"])
        assert any(
            line["kind"] == "removed" and line["text"] == "Original body."
            for line in proposed_item["diff"]
        )
        assert any(
            line["kind"] == "added" and line["text"] == "Updated body."
            for line in proposed_item["diff"]
        )

        submitted = await call_tool(
            session,
            "review_submit",
            {
                "kind": "wiki_page",
                "target_id": submit_page,
                "proposal": {"body": "Updated body."},
                "reason": "Review the update.",
            },
        )
        submitted_item = submitted["review_item"]
        assert source_id not in json.dumps(submitted)
        assert submitted_item["current"]["sources"] == []
        assert submitted_item["proposed"]["sources"] == []
        assert all(source_id not in line["text"] for line in submitted_item["diff"])

        status = await call_tool(
            session,
            "review_status",
            {"review_item_id": submitted_item["id"]},
        )
        assert source_id not in json.dumps(status)
        assert status["items"][0]["current"]["sources"] == []
        assert status["items"][0]["proposed"]["sources"] == []
        assert all(source_id not in line["text"] for line in status["items"][0]["diff"])


async def test_mcp_writes_refuse_sensitive_pages(app: Any, database: Database) -> None:
    page_id = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="local-only-write-target",
        title="Local-only write target",
        body="Local-only body.",
        status="approved",
        sensitivity="personal",
    )
    await sync_wiki(app, database)
    token = await issue_token(database, "ada")

    async with mcp_session(app, "ada", token) as session:
        attempts = [
            ("wiki_apply", {"page_id": page_id, "body": "A silent overwrite."}),
            ("wiki_propose", {"page_id": page_id, "body": "A silent proposal."}),
            ("review_submit", {"kind": "wiki_page", "target_id": page_id}),
        ]
        for tool, arguments in attempts:
            result = await session.call_tool(tool, arguments)
            error = error_payload(result)
            assert error["code"] == "mcp.sensitivity_blocked"
            assert error["details"]["sensitivity"] == "personal"
            assert error["details"]["page_id"] == page_id

    async with database.session() as db:
        audits = list(
            await db.scalars(
                select(AuditLog).where(
                    AuditLog.action == "sensitivity.blocked",
                    AuditLog.target_id == page_id,
                )
            )
        )
    assert len(audits) == len(attempts)


async def test_wiki_apply_rejects_an_approved_page_instead_of_overwriting_it(
    app: Any, database: Database
) -> None:
    page_id = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="protected-recursion",
        title="Protected recursion",
        body="The approved wording.",
        status="approved",
    )
    await sync_wiki(app, database)

    token = await issue_token(database, "ada")
    async with mcp_session(app, "ada", token) as session:
        result = await session.call_tool(
            "wiki_apply",
            {"page_id": page_id, "body": "A silent overwrite."},
        )
        error = error_payload(result)

    assert error["code"] == "mcp.conflict"
    assert error["details"] == {"page_id": page_id, "status": "approved"}

    async with mcp_session(app, "ada", token) as session:
        current = await call_tool(session, "wiki_get", {"page_id": page_id})
    assert current["body"] == "The approved wording."
    assert current["status"] == "approved"
