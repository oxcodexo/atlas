"""Public read-only friend MCP endpoint contract tests.

These tests exercise the public HTTP/MCP seam at ``/mcp`` with real friend API
keys, real PostgreSQL migrations, and the MCP SDK's legacy and current clients.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select

from atlas.config import Settings
from atlas.db import Database
from atlas.friend_keys import create_friend_key, revoke_friend_key
from atlas.models import AuditLog, FriendApiKey, Source
from tests.test_mcp import seed_source, seed_wiki_page, sync_wiki

FRIEND_TOOLS = {
    "wiki_index",
    "wiki_search",
    "wiki_get",
    "source_search",
    "source_get_page",
}
HIDDEN_TOOLS = {
    "wiki_apply",
    "wiki_propose",
    "review_submit",
    "review_status",
    "review_decide",
    "quiz_generate",
    "quiz_get",
    "quiz_attempts",
    "quiz_progress_get",
    "quiz_grade",
    "quiz_progress_save",
    "sandbox_run",
    "progress_get",
    "mastery_get",
    "wiki_lint",
    "user_profile",
    "sandbox_exec",
    "totally_unknown",
}

PROTECTED_RESOURCE_METADATA = "http://127.0.0.1:8000/.well-known/oauth-protected-resource/mcp"


async def post_jsonrpc(
    app: Any,
    path: str,
    *,
    headers: dict[str, str] | None = None,
) -> httpx2.Response:
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://testserver") as http:
        return await http.post(
            path,
            headers=headers or {},
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "friend-contract-test", "version": "1"},
                },
            },
        )


@asynccontextmanager
async def friend_client(
    app: Any,
    secret: str,
    *,
    mode: str = "legacy",
    path: str = "/mcp",
) -> AsyncIterator[Client]:
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(
        transport=transport,
        base_url="http://testserver",
        headers={"Authorization": f"Bearer {secret}"},
    ) as http:
        stream = streamable_http_client(f"http://testserver{path}", http_client=http)
        async with Client(stream, mode=mode) as client:  # type: ignore[arg-type]
            yield client


async def issue_friend_key(
    database: Database,
    *,
    label: str = "Friend key",
    courses: tuple[str, ...] = ("ada",),
    expires_at: datetime | None = None,
) -> tuple[uuid.UUID, str]:
    async with database.session() as session:
        row, secret = await create_friend_key(
            session,
            label=label,
            course_scopes=list(courses),
            expires_at=expires_at,
            actor="student",
            source="test",
        )
        return row.id, secret


def assert_instructions(instructions: str | None, secret: str) -> None:
    assert instructions is not None
    assert len(instructions) < 4096
    opening = instructions[:512]
    assert "ATLAS" in opening
    for tool in FRIEND_TOOLS:
        assert tool in opening
    assert "approved" in opening.casefold()
    assert "read-only" in opening.casefold()
    assert "cite" in opening.casefold()
    assert "/connect" in opening
    assert secret not in instructions
    assert "atlas_fk_" not in instructions
    assert "password" not in instructions.casefold()
    assert "token" not in instructions.casefold()


async def test_public_friend_mcp_rejects_missing_invalid_and_revoked_credentials(
    app: Any,
    database: Database,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _key_id, active_secret = await issue_friend_key(database)
    revoked_id, revoked_secret = await issue_friend_key(database, label="Revoked")
    async with database.session() as session:
        await revoke_friend_key(session, revoked_id, actor="student", source="test")
    expired_id, expired_secret = await issue_friend_key(
        database,
        label="Expired",
        expires_at=datetime.now(UTC) - timedelta(hours=1),
    )
    assert expired_id

    cases: list[tuple[dict[str, Any], str]] = [
        ({}, "/mcp"),
        ({"Authorization": "Bearer not-a-friend-key"}, "/mcp"),
        ({"Authorization": f"Bearer {revoked_secret}"}, "/mcp"),
        ({"Authorization": f"Bearer {expired_secret}"}, "/mcp"),
        ({"Authorization": f"Basic {active_secret}"}, "/mcp"),
        ({}, f"/mcp?token={active_secret}"),
    ]
    for headers, path in cases:
        response = await post_jsonrpc(app, path, headers=headers)
        assert response.status_code == 401, (headers, path, response.text)
        assert response.headers["www-authenticate"] == (
            f'Bearer resource_metadata="{PROTECTED_RESOURCE_METADATA}"'
        )
        body = response.text
        assert active_secret not in body
        assert revoked_secret not in body
        assert expired_secret not in body
        assert response.json()["error"]["code"] == "mcp.unauthorized"
        assert response.json()["error"]["details"] == {}

    monkeypatch.setattr(settings, "mcp_origin", "https://mcp.example.test")
    configured = await post_jsonrpc(app, "/mcp")
    assert configured.status_code == 401
    assert configured.headers["www-authenticate"] == (
        'Bearer resource_metadata="'
        "https://mcp.example.test/.well-known/oauth-protected-resource/mcp"
        '"'
    )


async def test_public_friend_mcp_accepts_a_direct_key_and_updates_last_used(
    app: Any, database: Database
) -> None:
    key_id, secret = await issue_friend_key(database, label="Alice laptop")

    response = await post_jsonrpc(
        app,
        "/mcp",
        headers={"Authorization": f"Bearer {secret}"},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["result"]["serverInfo"]["name"] == "atlas"
    assert secret not in response.text

    async with database.session() as session:
        row = await session.get(FriendApiKey, key_id)
        assert row is not None
        assert row.last_used_at is not None


async def test_public_friend_mcp_exposes_exact_tools_and_instructions_in_both_eras(
    app: Any, database: Database
) -> None:
    _key_id, secret = await issue_friend_key(database)
    expected_protocol = {
        "legacy": "2025-11-25",
        "auto": "2026-07-28",
        "2026-07-28": "2026-07-28",
    }
    for mode, protocol_version in expected_protocol.items():
        async with friend_client(app, secret, mode=mode) as client:
            assert client.protocol_version == protocol_version
            if mode != "2026-07-28":
                assert_instructions(client.instructions, secret)
            result = await client.list_tools()
            tools = {tool.name: tool for tool in result.tools}
            assert set(tools) == FRIEND_TOOLS
            for _name, tool in tools.items():
                assert tool.title
                assert tool.description
                assert "ATLAS" in tool.description or "course" in tool.description.casefold()
                assert tool.output_schema is not None
                assert tool.output_schema["type"] == "object"
                assert tool.input_schema["type"] == "object"
                assert tool.input_schema.get("additionalProperties") is False
                annotations = tool.annotations
                assert annotations is not None
                assert annotations.title
                assert annotations.read_only_hint is True
                assert annotations.destructive_hint is False
                assert annotations.idempotent_hint is True
                assert annotations.open_world_hint is False
            assert tools["wiki_search"].input_schema["required"] == ["query"]
            assert "status" not in tools["wiki_search"].input_schema["properties"]
            assert set(
                tools["wiki_search"].input_schema["properties"]["type"]["anyOf"][0]["enum"]
            ) == {
                "concept",
                "source",
                "synthesis",
                "report",
            }
            assert tools["source_get_page"].input_schema["required"] == ["source_id", "page"]


async def test_public_friend_mcp_rejects_every_hidden_tool_and_audits_the_attempt(
    app: Any, database: Database
) -> None:
    key_id, secret = await issue_friend_key(database, label="Alice laptop")

    async with friend_client(app, secret, mode="2026-07-28") as client:
        await client.list_tools()
        for name in sorted(HIDDEN_TOOLS):
            result = await client.call_tool(name, {})
            assert result.is_error is True
            assert result.structured_content is None
            payload = result.content[0]
            assert payload.type == "text"
            body = json.loads(payload.text)
            assert body["error"]["code"] in {"mcp.unsupported_tool", "mcp.forbidden_scope"}
            assert body["error"]["details"].get("tool") == name

    async with database.session() as session:
        rows = list(
            await session.scalars(
                select(AuditLog).where(AuditLog.action == "mcp.tool_call").order_by(AuditLog.id)
            )
        )

    assert [row.target_id for row in rows] == sorted(HIDDEN_TOOLS)
    for row in rows:
        assert row.actor == "friend:Alice laptop"
        assert row.target_type == "mcp_tool"
        assert row.details["tool"] == row.target_id
        assert row.details["status"] == "error"
        assert row.details["error_code"] in {"mcp.unsupported_tool", "mcp.forbidden_scope"}
        assert row.details["key_id"] == str(key_id)
        assert row.details["key_label"] == "Alice laptop"
        assert row.details["auth_type"] == "api_key"
        assert "oauth_client" not in row.details
        assert secret not in str(row.details)


async def call_ok(client: Client, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    result = await client.call_tool(name, arguments)
    assert result.is_error is not True, result.content
    assert result.structured_content is not None
    payload = json.loads(result.content[0].text)
    assert payload == result.structured_content
    return payload


def call_error(result: Any) -> dict[str, Any]:
    assert result.is_error is True
    assert result.structured_content is None
    payload = json.loads(result.content[0].text)
    assert set(payload) == {"error"}
    return payload["error"]


async def test_public_friend_mcp_projects_approved_pages_and_course_scopes(
    app: Any, database: Database, settings: Settings
) -> None:
    key_id, secret = await issue_friend_key(database, label="Alice laptop", courses=("ada",))
    personal_source, _ = await seed_source(
        database,
        course="ada",
        sensitivity="personal",
        title="Ada personal source",
        text="Recursion personal source secret.",
    )
    visible = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="recursion",
        title="Recursion",
        body="Recursion is a function that calls itself.",
    )
    draft = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="draft-recursion",
        title="Draft recursion",
        body="Recursion draft secret.",
        status="draft",
    )
    note = seed_wiki_page(
        app,
        course="ada",
        page_type="note",
        slug="recursion-note",
        title="Recursion note",
        body="Recursion note secret.",
        status="approved",
    )
    deprecated = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="deprecated-recursion",
        title="Deprecated recursion",
        body="Recursion deprecated secret.",
        status="deprecated",
    )
    withdrawn = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="withdrawn-recursion",
        title="Withdrawn recursion",
        body="Recursion withdrawn secret.",
        status="withdrawn",
    )
    personal_frontmatter = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="personal-recursion",
        title="Personal recursion",
        body="Recursion personal frontmatter secret.",
        sensitivity="personal",
    )
    personal_evidence = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="personal-evidence-recursion",
        title="Personal evidence recursion",
        body="Recursion personal evidence secret.",
        sources=[
            {
                "source_id": personal_source,
                "page": 1,
                "quote": "Recursion personal source secret.",
                "bbox": [0.1, 0.1, 0.9, 0.2],
            }
        ],
    )
    out_of_scope = seed_wiki_page(
        app,
        course="euler",
        page_type="concept",
        slug="graphs",
        title="Graphs",
        body="Recursion graphs outside the grant.",
    )
    await sync_wiki(app, database)

    async with friend_client(app, secret, mode="legacy") as client:
        root = await call_ok(client, "wiki_index", {"reason": "orientation"})
        assert [course["course"] for course in root["root"]["courses"]] == ["ada"]
        assert root["root"]["courses"][0]["page_count"] == 1
        assert root["root"]["courses"][0]["approved_count"] == 1

        ada_index = await call_ok(client, "wiki_index", {"course": "ada"})
        assert [page["id"] for page in ada_index["course"]["pages"]] == [visible]
        assert ada_index["course"]["page_count"] == 1
        assert ada_index["course"]["approved_count"] == 1
        assert all(
            page["type"] in {"concept", "source", "synthesis", "report"}
            and page["status"] == "approved"
            for page in ada_index["course"]["pages"]
        )

        forbidden_index = await client.call_tool("wiki_index", {"course": "euler"})
        forbidden = call_error(forbidden_index)
        assert forbidden["code"] == "mcp.forbidden_scope"
        assert forbidden["details"] == {"course": "euler"}

        search = await call_ok(client, "wiki_search", {"query": "recursion"})
        assert [item["id"] for item in search["items"]] == [visible]
        assert search["items"][0]["status"] == "approved"
        assert search["items"][0]["citation_url"] == (f"{settings.public_base_url}/wiki/{visible}")

        typed = await call_ok(client, "wiki_search", {"query": "recursion", "type": "concept"})
        assert [item["id"] for item in typed["items"]] == [visible]
        note_search = await client.call_tool("wiki_search", {"query": "recursion", "type": "note"})
        assert call_error(note_search)["code"] == "mcp.validation_error"
        status_override = await client.call_tool(
            "wiki_search", {"query": "recursion", "status": "draft"}
        )
        assert call_error(status_override)["code"] == "mcp.validation_error"
        forbidden_search = await client.call_tool(
            "wiki_search", {"query": "recursion", "course": "euler"}
        )
        assert call_error(forbidden_search)["code"] == "mcp.forbidden_scope"

        detail = await call_ok(client, "wiki_get", {"page_id": visible})
        assert detail["id"] == visible
        assert detail["status"] == "approved"
        assert detail["editable"] is False
        assert detail["citation_anchor"] == f"/wiki/{visible}"
        assert detail["citation_url"] == f"{settings.public_base_url}/wiki/{visible}"

        for hidden in (
            draft,
            note,
            deprecated,
            withdrawn,
            personal_evidence,
            out_of_scope,
        ):
            result = await client.call_tool("wiki_get", {"page_id": hidden})
            error = call_error(result)
            assert error["code"] == "mcp.not_found", (hidden, error)
            assert error["details"] == {"page_id": hidden}
            for title in (
                "Draft recursion",
                "Recursion note",
                "Deprecated recursion",
                "Withdrawn recursion",
                "Personal evidence recursion",
                "Graphs",
            ):
                assert title not in json.dumps(error)

        personal = await client.call_tool("wiki_get", {"page_id": personal_frontmatter})
        personal_error = call_error(personal)
        assert personal_error["code"] == "mcp.sensitivity_blocked"
        assert personal_error["details"] == {
            "boundary": "mcp",
            "sensitivity": "personal",
            "page_id": personal_frontmatter,
        }

    async with database.session() as session:
        key_row = await session.get(FriendApiKey, key_id)
        assert key_row is not None
        assert key_row.last_used_at is not None
        scopes = list(
            await session.scalars(
                select(AuditLog).where(AuditLog.action == "mcp.tool_call").order_by(AuditLog.id)
            )
        )
    forbidden_rows = [
        row for row in scopes if row.details.get("error_code") == "mcp.forbidden_scope"
    ]
    assert forbidden_rows
    for row in forbidden_rows:
        assert row.actor == "friend:Alice laptop"
        assert row.details["course"] == "euler"
        assert row.details["tool"] in {"wiki_index", "wiki_search"}
        assert row.details["key_id"] == str(key_id)
        assert row.details["key_label"] == "Alice laptop"
        assert row.details["auth_type"] == "api_key"
        assert "oauth_client" not in row.details

    async with database.session() as session:
        blocked = list(
            await session.scalars(select(AuditLog).where(AuditLog.action == "sensitivity.blocked"))
        )
    assert len(blocked) == 1
    assert blocked[0].actor == "friend:Alice laptop"
    assert blocked[0].target_type == "wiki_page"
    assert blocked[0].target_id == personal_frontmatter
    assert blocked[0].details == {
        "boundary": "mcp",
        "sensitivity": "personal",
        "page_id": personal_frontmatter,
    }


async def test_public_friend_mcp_filters_links_evidence_and_sources(
    app: Any, database: Database, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    public_base = "https://study.example.test"
    monkeypatch.setattr(settings, "public_base_url", public_base)
    monkeypatch.setattr(app.state.wiki, "public_base_url", public_base)

    _key_id, secret = await issue_friend_key(database, label="Alice laptop", courses=("ada",))
    visible_source, visible_source_page = await seed_source(
        database,
        course="ada",
        sensitivity="course",
        title="Ada visible recursion",
        text="Recursion visible evidence.",
    )
    euler_source, _ = await seed_source(
        database,
        course="euler",
        sensitivity="course",
        title="Euler out of scope recursion",
        text="Recursion out of scope secret.",
    )
    personal_source, _ = await seed_source(
        database,
        course="ada",
        sensitivity="personal",
        title="Ada personal recursion",
        text="Recursion personal secret.",
    )
    restricted_source, _ = await seed_source(
        database,
        course="ada",
        sensitivity="restricted",
        title="Ada restricted recursion",
        text="Recursion restricted secret.",
    )
    trashed_source, _ = await seed_source(
        database,
        course="ada",
        sensitivity="course",
        title="Ada trashed recursion",
        text="Recursion trashed secret.",
    )
    async with database.session() as session:
        trashed = await session.get(Source, uuid.UUID(trashed_source))
        assert trashed is not None
        trashed.trashed_at = datetime.now(UTC)
        await session.commit()

    visible_target = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="target",
        title="Visible target",
        body="Recursion target.",
    )
    draft_target = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="draft-target",
        title="Draft target",
        body="Recursion draft target.",
        status="draft",
    )
    note_target = seed_wiki_page(
        app,
        course="ada",
        page_type="note",
        slug="note-target",
        title="Note target",
        body="Recursion note target.",
        status="approved",
    )
    out_of_scope_target = seed_wiki_page(
        app,
        course="euler",
        page_type="concept",
        slug="graphs",
        title="Out of scope target",
        body="Recursion graphs target.",
    )
    hidden_by_evidence = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="hidden-evidence",
        title="Hidden evidence page",
        body="Recursion hidden evidence.",
        sources=[
            {
                "source_id": personal_source,
                "page": 1,
                "quote": "Recursion personal secret.",
                "bbox": [0.1, 0.1, 0.9, 0.2],
            }
        ],
    )
    deprecated_target = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="deprecated-target",
        title="Deprecated target",
        body="Recursion deprecated target.",
        status="deprecated",
    )
    withdrawn_target = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="withdrawn-target",
        title="Withdrawn target",
        body="Recursion withdrawn target.",
        status="withdrawn",
    )
    personal_target = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="personal-target",
        title="Personal target",
        body="Recursion personal target.",
        sensitivity="personal",
    )
    main_page = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="main",
        title="Main recursion",
        body=(
            "Recursion main body. "
            f"[[{draft_target}|Draft target]] Links "
            f"[[{visible_target}]], [[{visible_target}|Visible target]], "
            f"[Visible target](/wiki/{visible_target}), "
            f"[Visible relative](target.md), "
            f"[Visible section](/wiki/{visible_target}#recursion), "
            "[External](https://example.test/recursion), "
            f"[Visible source](/sources/{visible_source}?page=1), "
            f"[[{draft_target}|Draft target]], [[{note_target}]], "
            f"[[{out_of_scope_target}]], [[{hidden_by_evidence}]], "
            f"[[{deprecated_target}]], [[{withdrawn_target}]], "
            f"[[{personal_target}]], [[ada.concept.missing]], "
            f"[Draft target](/wiki/{draft_target}), "
            f"[Note target](/wiki/{note_target}), "
            f"[Out of scope target](/wiki/{out_of_scope_target}), "
            f"[Hidden evidence page](/wiki/{hidden_by_evidence}), "
            f"[Deprecated target](/wiki/{deprecated_target}), "
            f"[Withdrawn target](/wiki/{withdrawn_target}), "
            f"[Personal target](/wiki/{personal_target}), "
            f"[Draft path](../concepts/draft-target.md), "
            f"[Hidden source](/sources/{euler_source}?page=1), "
            f"[Personal source](/sources/{personal_source}?page=1)."
        ),
        sources=[
            {
                "source_id": visible_source,
                "page": 1,
                "quote": "Recursion visible evidence.",
                "bbox": [0.1, 0.1, 0.9, 0.2],
            },
            {
                "source_id": euler_source,
                "page": 1,
                "quote": "Recursion out of scope secret.",
                "bbox": [0.1, 0.1, 0.9, 0.2],
            },
            {
                "source_id": trashed_source,
                "page": 1,
                "quote": "Recursion trashed secret.",
                "bbox": [0.1, 0.1, 0.9, 0.2],
            },
        ],
        extra_frontmatter={"source_id": euler_source},
    )
    await sync_wiki(app, database)

    async with friend_client(app, secret, mode="2026-07-28") as client:
        detail = await call_ok(client, "wiki_get", {"page_id": main_page})
        assert detail["links"] == {
            visible_target: visible_target,
            "target.md": visible_target,
        }
        body = detail["body"]
        assert detail["snippet"].startswith("Recursion main body.")
        for preserved in (
            f"[[{visible_target}]]",
            f"[[{visible_target}|Visible target]]",
            f"[Visible target](/wiki/{visible_target})",
            "[Visible relative](target.md)",
            f"[Visible section](/wiki/{visible_target}#recursion)",
            "[External](https://example.test/recursion)",
            f"[Visible source](/sources/{visible_source}?page=1)",
        ):
            assert preserved in body, preserved
        serialized = json.dumps(detail)
        for hidden_marker in (
            draft_target,
            note_target,
            out_of_scope_target,
            hidden_by_evidence,
            deprecated_target,
            withdrawn_target,
            personal_target,
            euler_source,
            personal_source,
            "ada.concept.missing",
            "Draft target",
            "Note target",
            "Out of scope target",
            "Hidden evidence page",
            "Deprecated target",
            "Withdrawn target",
            "Personal target",
            "draft-target.md",
            "note-target.md",
            "graphs.md",
            "hidden-evidence.md",
            "deprecated-target.md",
            "withdrawn-target.md",
            "personal-target.md",
        ):
            assert hidden_marker not in body, hidden_marker
            assert hidden_marker not in serialized, hidden_marker
        assert detail["citation_url"] == f"{public_base}/wiki/{main_page}"
        assert [item["source_id"] for item in detail["sources"]] == [visible_source]
        assert [item["source_id"] for item in detail["frontmatter"]["sources"]] == [visible_source]
        assert "source_id" not in detail["frontmatter"]
        assert [item["source_id"] for item in detail["evidence"]["items"]] == [visible_source]
        assert detail["evidence"]["summary"]["total"] == 1
        assert detail["evidence"]["summary"]["resolved"] == 1
        evidence_item = detail["evidence"]["items"][0]
        assert evidence_item["citation_url"].startswith(
            f"{public_base}/sources/{visible_source}?page=1"
        )

        hidden = await client.call_tool("wiki_get", {"page_id": hidden_by_evidence})
        assert call_error(hidden)["code"] == "mcp.not_found"

        search = await call_ok(client, "wiki_search", {"query": "recursion"})
        search_ids = {item["id"] for item in search["items"]}
        assert main_page in search_ids
        assert visible_target in search_ids
        assert hidden_by_evidence not in search_ids
        assert out_of_scope_target not in search_ids
        assert draft_target not in search_ids
        assert note_target not in search_ids
        main_item = next(item for item in search["items"] if item["id"] == main_page)
        assert [item["source_id"] for item in main_item["evidence"]] == [visible_source]
        assert main_item["citation_url"] == f"{public_base}/wiki/{main_page}"
        assert all(
            item["citation_url"].startswith(f"{public_base}/wiki/") for item in search["items"]
        )

        source_results = await call_ok(client, "source_search", {"query": "recursion"})
        source_ids = {item["source_id"] for item in source_results["items"]}
        assert source_ids == {visible_source}
        assert source_results["items"][0]["citation_url"].startswith(
            f"{public_base}/sources/{visible_source}?page=1"
        )
        assert all(
            item["citation_url"].startswith(f"{public_base}/sources/")
            for item in source_results["items"]
        )

        forbidden_source_search = await client.call_tool(
            "source_search", {"query": "recursion", "course": "euler"}
        )
        assert call_error(forbidden_source_search)["code"] == "mcp.forbidden_scope"

        source_page = await call_ok(
            client, "source_get_page", {"source_id": visible_source, "page": 1}
        )
        assert source_page["page"]["id"] == visible_source_page
        assert source_page["citation_url"].startswith(
            f"{public_base}/sources/{visible_source}?page=1"
        )
        assert source_page["source"]["sensitivity"] == "course"

        out_of_scope_page = await client.call_tool(
            "source_get_page", {"source_id": euler_source, "page": 1}
        )
        out_of_scope_error = call_error(out_of_scope_page)
        assert out_of_scope_error["code"] == "mcp.not_found"
        assert out_of_scope_error["details"] == {"source_id": euler_source, "page": 1}
        assert "Euler out of scope recursion" not in json.dumps(out_of_scope_error)
        assert "out of scope secret" not in json.dumps(out_of_scope_error)

        trashed_page = await client.call_tool(
            "source_get_page", {"source_id": trashed_source, "page": 1}
        )
        assert call_error(trashed_page)["code"] == "mcp.not_found"

        missing_page = await client.call_tool(
            "source_get_page", {"source_id": visible_source, "page": 2}
        )
        assert call_error(missing_page)["code"] == "mcp.not_found"

        invalid_source = await client.call_tool(
            "source_get_page", {"source_id": "not-a-uuid", "page": 1}
        )
        invalid_error = call_error(invalid_source)
        assert invalid_error["code"] == "mcp.validation_error"
        assert invalid_error["details"]["errors"]

        for sensitive_source, sensitivity in (
            (personal_source, "personal"),
            (restricted_source, "restricted"),
        ):
            sensitive = await client.call_tool(
                "source_get_page", {"source_id": sensitive_source, "page": 1}
            )
            sensitive_error = call_error(sensitive)
            assert sensitive_error["code"] == "mcp.sensitivity_blocked"
            assert sensitive_error["details"] == {
                "boundary": "mcp",
                "sensitivity": sensitivity,
                "source_id": sensitive_source,
                "page": 1,
            }

    async with database.session() as session:
        blocked = list(
            await session.scalars(
                select(AuditLog)
                .where(AuditLog.action == "sensitivity.blocked")
                .order_by(AuditLog.id)
            )
        )
    assert {row.target_id for row in blocked} == {personal_source, restricted_source}
    for row in blocked:
        assert row.target_type == "source"
        assert row.actor == "friend:Alice laptop"
        assert row.details["boundary"] == "mcp"
        assert row.details["source_id"] == row.target_id
        assert row.details["page"] == 1


async def test_public_friend_mcp_audits_calls_and_keeps_audit_best_effort(
    app: Any, database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    key_id, secret = await issue_friend_key(database, label="Alice laptop", courses=("ada",))
    personal_source, _ = await seed_source(
        database,
        course="ada",
        sensitivity="personal",
        title="Ada private source",
        text="Recursion private.",
    )
    await sync_wiki(app, database)

    async with friend_client(app, secret, mode="legacy") as client:
        await call_ok(client, "wiki_index", {})
        forbidden = await client.call_tool(
            "source_search", {"query": "secret search phrase", "course": "euler"}
        )
        assert call_error(forbidden)["code"] == "mcp.forbidden_scope"
        hidden_tool = await client.call_tool("wiki_apply", {})
        assert call_error(hidden_tool)["code"] in {
            "mcp.unsupported_tool",
            "mcp.forbidden_scope",
        }
        blocked = await client.call_tool(
            "source_get_page", {"source_id": personal_source, "page": 1}
        )
        assert call_error(blocked)["code"] == "mcp.sensitivity_blocked"

    async with database.session() as session:
        rows = list(
            await session.scalars(
                select(AuditLog).where(AuditLog.action == "mcp.tool_call").order_by(AuditLog.id)
            )
        )
    assert [row.target_id for row in rows] == [
        "wiki_index",
        "source_search",
        "wiki_apply",
        "source_get_page",
    ]
    for row in rows:
        assert row.actor == "friend:Alice laptop"
        assert row.target_type == "mcp_tool"
        assert row.details["key_id"] == str(key_id)
        assert row.details["key_label"] == "Alice laptop"
        assert row.details["auth_type"] == "api_key"
        assert "oauth_client" not in row.details
        assert row.details["tool"] == row.target_id
        assert secret not in str(row.details)
        assert "secret search phrase" not in str(row.details)
    assert rows[0].details["status"] == "ok"
    assert "error_code" not in rows[0].details
    assert rows[1].details["status"] == "error"
    assert rows[1].details["error_code"] == "mcp.forbidden_scope"
    assert rows[1].details["course"] == "euler"
    assert rows[2].details["status"] == "error"
    assert rows[2].details["error_code"] in {"mcp.unsupported_tool", "mcp.forbidden_scope"}
    assert rows[3].details["status"] == "error"
    assert rows[3].details["error_code"] == "mcp.sensitivity_blocked"
    assert rows[3].details["boundary"] == "mcp"
    assert rows[3].details["sensitivity"] == "personal"

    # Audit failures are best-effort and never change tool outcomes.
    from atlas import friend_mcp as friend_mcp_module

    async def failing_audit(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("audit storage unavailable")

    monkeypatch.setattr(friend_mcp_module, "_audit_write", failing_audit)
    monkeypatch.setattr(friend_mcp_module, "audit_blocked", failing_audit)
    async with friend_client(app, secret, mode="2026-07-28") as client:
        index = await call_ok(client, "wiki_index", {})
        assert [course["course"] for course in index["root"]["courses"]] == ["ada"]
        sensitive = await client.call_tool(
            "source_get_page", {"source_id": personal_source, "page": 1}
        )
        assert call_error(sensitive)["code"] == "mcp.sensitivity_blocked"


async def test_public_friend_mcp_preserves_validation_and_isolates_internal_mcp(
    app: Any, database: Database, settings: Settings
) -> None:
    _key_id, friend_secret = await issue_friend_key(
        database, label="Alice laptop", courses=("ada",)
    )
    async with database.session() as session:
        from atlas.mcp_tokens import rotate_mcp_token

        owner_token = await rotate_mcp_token(session, "ada")

    async with friend_client(app, friend_secret, mode="legacy") as client:
        too_many = await client.call_tool("wiki_search", {"query": "ada", "limit": 51})
        assert call_error(too_many)["code"] == "mcp.validation_error"
        blank = await client.call_tool("wiki_search", {"query": "   "})
        assert call_error(blank)["code"] == "mcp.validation_error"
        missing_get = await client.call_tool("wiki_get", {})
        assert call_error(missing_get)["code"] == "mcp.validation_error"
        bad_page = await client.call_tool(
            "source_get_page",
            {"source_id": str(uuid.uuid4()), "page": 0},
        )
        assert call_error(bad_page)["code"] == "mcp.validation_error"
        unknown_source = await client.call_tool(
            "source_get_page",
            {"source_id": str(uuid.uuid4()), "page": 1},
        )
        assert call_error(unknown_source)["code"] == "mcp.not_found"

    # Owner tokens are not accepted by the public endpoint.
    owner_on_public = await post_jsonrpc(
        app,
        "/mcp",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert owner_on_public.status_code == 401
    assert owner_on_public.headers["www-authenticate"] == (
        f'Bearer resource_metadata="{PROTECTED_RESOURCE_METADATA}"'
    )
    assert owner_on_public.json()["error"]["code"] == "mcp.unauthorized"

    # Friend keys are not accepted by internal scope endpoints, and the exact
    # public route does not capture internal scope paths.
    friend_on_internal = await post_jsonrpc(
        app,
        "/mcp/ada",
        headers={"Authorization": f"Bearer {friend_secret}"},
    )
    assert friend_on_internal.status_code == 401
    assert friend_on_internal.headers["www-authenticate"] == 'Bearer realm="atlas-mcp"'
    assert friend_on_internal.json()["error"]["code"] == "mcp.unauthorized"

    unknown_internal = await post_jsonrpc(
        app,
        "/mcp/not-a-scope",
        headers={"Authorization": f"Bearer {friend_secret}"},
    )
    assert unknown_internal.status_code == 404
    assert unknown_internal.json()["error"]["code"] == "mcp.not_found"

    # The public endpoint returns no redirect and no CORS headers, even for
    # origins the owner uses on the Study app and Control UI.
    for origin in ("https://untrusted.example", settings.public_base_url):
        response = await post_jsonrpc(
            app,
            "/mcp",
            headers={
                "Authorization": f"Bearer {friend_secret}",
                "Origin": origin,
            },
        )
        assert response.status_code == 200
        assert "location" not in response.headers
        assert "access-control-allow-origin" not in response.headers
