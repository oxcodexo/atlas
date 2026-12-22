"""MCP contract tests: tools, schemas, auth, scope, and sensitivity."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any, NamedTuple, cast

import httpx2
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select

from atlas.db import Database
from atlas.mcp_tokens import rotate_mcp_token
from atlas.models import AuditLog, Chunk, McpToken, Source, SourcePage, User
from atlas.scopes import COURSE_CODES, MCP_SCOPES
from atlas.security import Security
from atlas.wiki import WikiPageRecord, isoformat, page_id_for, page_path_for

READ_TOOLS = {
    "wiki_index",
    "wiki_search",
    "wiki_get",
    "source_search",
    "source_get_page",
    "wiki_lint",
    "user_profile",
    "quiz_get",
    "quiz_attempts",
    "quiz_progress_get",
    "progress_get",
    "mastery_get",
}
WRITE_TOOLS = {
    "wiki_apply",
    "wiki_propose",
    "review_submit",
    "review_status",
    "review_decide",
    "quiz_generate",
    "quiz_grade",
    "quiz_progress_save",
    "sandbox_run",
}


async def issue_token(
    database: Database,
    scope: str,
    *,
    token: str | None = None,
) -> str:
    async with database.session() as session:
        return await rotate_mcp_token(session, scope, token=token)


@asynccontextmanager
async def mcp_session(
    app: Any,
    scope: str,
    token: str,
) -> AsyncIterator[ClientSession]:
    transport = httpx2.ASGITransport(app=app)
    async with (
        httpx2.AsyncClient(
            transport=transport,
            base_url="http://testserver",
            headers={"Authorization": f"Bearer {token}"},
        ) as http,
        streamable_http_client(f"http://testserver/mcp/{scope}", http_client=http) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        yield session


async def post_jsonrpc(
    app: Any,
    path: str,
    *,
    token: str | None = None,
) -> httpx2.Response:
    transport = httpx2.ASGITransport(app=app)
    headers = {"Authorization": f"Bearer {token}"} if token is not None else {}
    async with httpx2.AsyncClient(transport=transport, base_url="http://testserver") as http:
        return await http.post(
            path,
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "contract-test", "version": "1"},
                },
            },
        )


async def seed_source(
    database: Database,
    *,
    course: str,
    sensitivity: str,
    title: str,
    text: str,
) -> tuple[str, str]:
    async with database.session() as session:
        source = Source(
            document_id=uuid.uuid4(),
            course=course,
            kind="slides",
            sensitivity=sensitivity,
            title=title,
            filename=f"{title.casefold().replace(' ', '-')}.pdf",
            media_type="application/pdf",
            sha256=hashlib.sha256(f"{title}:{uuid.uuid4()}".encode()).hexdigest(),
            size_bytes=len(text),
            version=1,
            status="ready",
            storage_path="",
            page_count=1,
        )
        session.add(source)
        await session.flush()
        page = SourcePage(
            source_id=source.id,
            page_number=1,
            engine="docling",
            markdown=text,
            text=text,
            quality_score=1.0,
            quality_status="ok",
            language="en",
            width=595.0,
            height=842.0,
            blocks=[
                {
                    "kind": "text",
                    "text": text,
                    "markdown": text,
                    "bbox": [0.1, 0.1, 0.9, 0.2],
                }
            ],
        )
        session.add(page)
        await session.flush()
        session.add(
            Chunk(
                source_id=source.id,
                source_page_id=page.id,
                page_number=1,
                chunk_index=0,
                text=text,
                content_hash=hashlib.sha256(text.encode()).hexdigest(),
                token_count=len(text.split()),
                bbox=[0.1, 0.1, 0.9, 0.2],
            )
        )
        await session.commit()
        return str(source.id), str(page.id)


def seed_wiki_page(
    app: Any,
    *,
    course: str,
    page_type: str,
    slug: str,
    title: str,
    body: str,
    status: str = "approved",
    sensitivity: str | None = None,
    sources: list[dict[str, Any]] | None = None,
    extra_frontmatter: dict[str, Any] | None = None,
) -> str:
    moment = isoformat(datetime.now(UTC))
    page_id = page_id_for(course, page_type, slug)
    frontmatter: dict[str, Any] = {
        "schema": "atlas/wiki/v1",
        "id": page_id,
        "course": course,
        "type": page_type,
        "title": title,
        "origin": "official",
        "ai_generated": False,
        "status": status,
        "reviewed_by": None,
        "reviewed_at": None,
        "sources": sources or [],
        "concepts": [],
        "tags": [],
        "created_at": moment,
        "updated_at": moment,
    }
    if sensitivity is not None:
        frontmatter["sensitivity"] = sensitivity
    if extra_frontmatter:
        frontmatter.update(extra_frontmatter)
    page = WikiPageRecord(
        id=page_id,
        course=course,
        type=page_type,
        title=title,
        origin="official",
        ai_generated=False,
        status=status,
        path=page_path_for(course, page_type, slug),
        body=body,
        frontmatter=frontmatter,
    )
    app.state.wiki.repository.write_page(page)
    return page_id


async def sync_wiki(app: Any, database: Database) -> None:
    async with database.session() as session:
        await app.state.wiki.sync(session)


def error_payload(result: Any) -> dict[str, Any]:
    assert result.is_error is True
    # An MCP client validates structuredContent against the tool's success
    # outputSchema even for errors; an error payload must stay in text content.
    assert result.structured_content is None
    payload = cast(dict[str, Any], json.loads(result.content[0].text))
    assert set(payload) == {"error"}
    return cast(dict[str, Any], payload["error"])


async def test_mcp_rejects_missing_invalid_and_mismatched_tokens(
    app: Any, database: Database
) -> None:
    ada_token = await issue_token(database, "ada")
    await issue_token(database, "euler")

    missing = await post_jsonrpc(app, "/mcp/ada")
    assert missing.status_code == 401
    assert missing.json() == {
        "error": {
            "code": "mcp.unauthorized",
            "message": "A bearer token is required.",
            "details": {},
        }
    }

    invalid = await post_jsonrpc(app, "/mcp/ada", token="not-a-real-token")
    assert invalid.status_code == 401
    assert invalid.json()["error"]["code"] == "mcp.unauthorized"

    mismatched = await post_jsonrpc(app, "/mcp/euler", token=ada_token)
    assert mismatched.status_code == 403
    assert mismatched.json() == {
        "error": {
            "code": "mcp.forbidden_scope",
            "message": "This token is not valid for the requested MCP scope.",
            "details": {},
        }
    }

    unknown = await post_jsonrpc(app, "/mcp/unknown", token=ada_token)
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "mcp.not_found"


async def test_every_scope_accepts_its_own_token(app: Any, database: Database) -> None:
    for scope in MCP_SCOPES:
        token = await issue_token(database, scope)
        async with mcp_session(app, scope, token) as session:
            profile = await session.call_tool("user_profile", {})
            assert profile.is_error is False


async def test_mcp_tokens_are_hashed_and_rotate_without_restart(
    app: Any, database: Database
) -> None:
    first = await issue_token(database, "ada", token="first-token-long-enough")
    second = await issue_token(database, "ada", token="second-token-long-enough")

    async with database.session() as session:
        row = await session.get(McpToken, "ada")
        assert row is not None
        assert row.token_hash == Security.token_hash(second)
        assert first not in row.token_hash
        assert row.rotated_at is not None

    old = await post_jsonrpc(app, "/mcp/ada", token=first)
    assert old.status_code == 401

    async with mcp_session(app, "ada", second) as session:
        tools = await session.list_tools()
        assert {tool.name for tool in tools.tools} == READ_TOOLS | WRITE_TOOLS


async def test_mcp_exposes_stable_read_tool_schemas(app: Any, database: Database) -> None:
    token = await issue_token(database, "atlas")
    async with mcp_session(app, "atlas", token) as session:
        result = await session.list_tools()

    tools = {tool.name: tool for tool in result.tools}
    assert set(tools) == READ_TOOLS | WRITE_TOOLS
    for name in READ_TOOLS:
        tool = tools[name]
        assert tool.input_schema["type"] == "object"
        assert tool.input_schema.get("additionalProperties") is False
        assert "reason" in tool.input_schema["properties"]
        assert tool.output_schema is not None
        assert tool.output_schema["type"] == "object"
        assert tool.annotations is not None
        assert tool.annotations.read_only_hint is True
        assert tool.annotations.destructive_hint is False

    assert tools["wiki_search"].input_schema["required"] == ["query"]
    assert tools["source_get_page"].input_schema["required"] == ["source_id", "page"]
    assert tools["user_profile"].input_schema.get("required", []) == []
    assert "username" not in tools["user_profile"].output_schema["properties"]
    assert "token" not in tools["user_profile"].output_schema["properties"]


async def test_mcp_exposes_stable_write_tool_schemas(app: Any, database: Database) -> None:
    token = await issue_token(database, "atlas")
    async with mcp_session(app, "atlas", token) as session:
        result = await session.list_tools()

    tools = {tool.name: tool for tool in result.tools}
    assert set(tools) == READ_TOOLS | WRITE_TOOLS
    for name in WRITE_TOOLS:
        tool = tools[name]
        assert tool.input_schema["type"] == "object"
        assert tool.input_schema.get("additionalProperties") is False
        assert "reason" in tool.input_schema["properties"]
        assert tool.output_schema is not None
        assert tool.output_schema["type"] == "object"
        assert tool.annotations is not None
        assert tool.annotations.destructive_hint is False

    assert tools["wiki_apply"].annotations.read_only_hint is False
    assert tools["wiki_propose"].annotations.read_only_hint is False
    assert tools["review_submit"].annotations.read_only_hint is False
    assert tools["review_status"].annotations.read_only_hint is True
    assert tools["review_decide"].annotations.read_only_hint is False
    assert "ATLAS only" in tools["review_decide"].description
    assert tools["quiz_generate"].annotations.read_only_hint is False
    assert tools["quiz_grade"].annotations.read_only_hint is False
    assert tools["quiz_progress_save"].annotations.read_only_hint is False
    assert tools["sandbox_run"].annotations.read_only_hint is False
    assert tools["quiz_get"].annotations.read_only_hint is True
    assert tools["quiz_attempts"].annotations.read_only_hint is True
    assert tools["quiz_progress_get"].annotations.read_only_hint is True
    assert tools["progress_get"].annotations.read_only_hint is True
    assert tools["mastery_get"].annotations.read_only_hint is True

    assert tools["wiki_apply"].input_schema.get("required", []) == []
    assert tools["wiki_propose"].input_schema["required"] == ["page_id"]
    assert tools["review_submit"].input_schema["required"] == ["kind", "target_id"]
    assert tools["review_status"].input_schema.get("required", []) == []
    assert tools["review_decide"].input_schema["required"] == [
        "review_item_id",
        "decision",
    ]
    assert tools["quiz_generate"].input_schema["required"] == ["concept_ids"]
    assert tools["quiz_get"].input_schema["required"] == ["quiz_id"]
    assert tools["quiz_attempts"].input_schema.get("required", []) == []
    assert tools["quiz_progress_get"].input_schema.get("required", []) == []
    assert tools["quiz_grade"].input_schema["required"] == ["quiz_id", "answers"]
    assert tools["quiz_progress_save"].input_schema["required"] == ["quiz_id"]
    assert tools["sandbox_run"].input_schema["required"] == ["exercise_id", "code"]
    assert tools["progress_get"].input_schema.get("required", []) == []
    assert tools["mastery_get"].input_schema.get("required", []) == []
    assert "review_item" in tools["wiki_propose"].output_schema["properties"]
    assert "items" in tools["review_status"].output_schema["properties"]
    assert "review_item" in tools["review_decide"].output_schema["properties"]
    assert "commit" in tools["review_decide"].output_schema["properties"]
    assert "quiz" in tools["quiz_generate"].output_schema["properties"]
    assert "attempt" in tools["quiz_grade"].output_schema["properties"]
    assert "items" in tools["quiz_attempts"].output_schema["properties"]
    assert "attempt" in tools["quiz_attempts"].output_schema["properties"]
    assert "in_progress" in tools["quiz_progress_get"].output_schema["properties"]
    assert "progress" in tools["quiz_progress_get"].output_schema["properties"]
    assert "progress" in tools["quiz_progress_save"].output_schema["properties"]
    assert "concepts" in tools["progress_get"].output_schema["properties"]
    assert "last_updated_at" in tools["progress_get"].output_schema["properties"]
    assert "concept" in tools["mastery_get"].output_schema["properties"]
    assert set(tools["sandbox_run"].output_schema["properties"]) == {
        "status",
        "feedback",
        "tests_passed",
        "tests_failed",
        "duration_ms",
    }


async def test_mcp_reads_across_courses_but_filters_sensitive_pages(
    app: Any, database: Database
) -> None:
    secret_source, _ = await seed_source(
        database,
        course="euler",
        sensitivity="restricted",
        title="Euler restricted answer key",
        text="Secret graph answer key",
    )
    _personal_source, _ = await seed_source(
        database,
        course="euler",
        sensitivity="personal",
        title="Euler personal notes",
        text="Private graph notes",
    )
    seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="recursion",
        title="Ada recursion",
        body="Recursive functions call themselves.",
    )
    seed_wiki_page(
        app,
        course="euler",
        page_type="concept",
        slug="graphs",
        title="Euler graphs",
        body="Graph traversal and Euler cycles.",
    )
    hidden_by_sensitivity = seed_wiki_page(
        app,
        course="euler",
        page_type="concept",
        slug="private-graph",
        title="Private Euler graph",
        body="A personal graph note.",
        sensitivity="personal",
    )
    hidden_by_evidence = seed_wiki_page(
        app,
        course="euler",
        page_type="concept",
        slug="answer-key",
        title="Euler answer key",
        body="Evidence from a restricted source.",
        sources=[
            {
                "source_id": secret_source,
                "page": 1,
                "quote": "Secret graph answer key",
                "bbox": [0.1, 0.1, 0.9, 0.2],
            }
        ],
    )
    await sync_wiki(app, database)

    token = await issue_token(database, "ada")
    async with mcp_session(app, "ada", token) as session:
        root = await session.call_tool("wiki_index", {})
        assert root.is_error is False
        root_payload = cast(dict[str, Any], root.structured_content)
        courses = {item["course"]: item for item in root_payload["root"]["courses"]}
        assert courses["ada"]["page_count"] == 1
        assert courses["euler"]["page_count"] == 1

        course_index = await session.call_tool("wiki_index", {"course": "euler"})
        assert course_index.is_error is False
        course_payload = cast(dict[str, Any], course_index.structured_content)
        assert [page["id"] for page in course_payload["course"]["pages"]] == [
            "euler.concept.graphs"
        ]

        own_index = await session.call_tool("wiki_index", {"course": "ada"})
        assert own_index.is_error is False
        own_payload = cast(dict[str, Any], own_index.structured_content)
        assert [page["id"] for page in own_payload["course"]["pages"]] == ["ada.concept.recursion"]

        search = await session.call_tool("wiki_search", {"query": "graph"})
        assert search.is_error is False
        search_payload = cast(dict[str, Any], search.structured_content)
        ids = {item["id"] for item in search_payload["items"]}
        assert "euler.concept.graphs" in ids
        assert hidden_by_sensitivity not in ids
        assert hidden_by_evidence not in ids

        visible = await session.call_tool("wiki_get", {"page_id": "euler.concept.graphs"})
        assert visible.is_error is False
        visible_payload = cast(dict[str, Any], visible.structured_content)
        assert visible_payload["id"] == "euler.concept.graphs"

        filtered = await session.call_tool("wiki_get", {"page_id": hidden_by_sensitivity})
        filtered_error = error_payload(filtered)
        assert filtered_error["code"] == "mcp.sensitivity_blocked"
        assert filtered_error["details"] == {
            "boundary": "mcp",
            "sensitivity": "personal",
            "page_id": hidden_by_sensitivity,
        }

        hidden = await session.call_tool("wiki_get", {"page_id": hidden_by_evidence})
        hidden_error = error_payload(hidden)
        assert hidden_error["code"] == "mcp.not_found"

        lint = await session.call_tool("wiki_lint", {"course": "euler"})
        assert lint.is_error is False
        lint_payload = cast(dict[str, Any], lint.structured_content)
        finding_pages = {
            finding["page_id"]
            for finding in lint_payload["findings"]
            if finding["page_id"] is not None
        }
        assert hidden_by_sensitivity not in finding_pages
        assert hidden_by_evidence not in finding_pages

    async with database.session() as db:
        audit_rows = list(
            await db.scalars(
                select(AuditLog).where(
                    AuditLog.action == "sensitivity.blocked",
                    AuditLog.target_type == "wiki_page",
                    AuditLog.target_id == hidden_by_sensitivity,
                )
            )
        )
    assert len(audit_rows) == 1
    assert audit_rows[0].actor == "mcp"
    assert audit_rows[0].details == {
        "boundary": "mcp",
        "sensitivity": "personal",
        "page_id": hidden_by_sensitivity,
    }


async def test_mcp_source_search_and_page_reads_exclude_sensitive_sources(
    app: Any, database: Database
) -> None:
    course_source, course_page = await seed_source(
        database,
        course="euler",
        sensitivity="course",
        title="Euler course slides",
        text="Graph traversal and Euler cycles",
    )
    restricted_source, _restricted_page = await seed_source(
        database,
        course="euler",
        sensitivity="restricted",
        title="Euler restricted slides",
        text="Secret graph answer key",
    )
    personal_source, _personal_page = await seed_source(
        database,
        course="euler",
        sensitivity="personal",
        title="Euler personal slides",
        text="Private graph notebook",
    )
    await seed_source(
        database,
        course="ada",
        sensitivity="course",
        title="Ada course slides",
        text="Recursive function invariants",
    )

    token = await issue_token(database, "ada")
    async with mcp_session(app, "ada", token) as session:
        search = await session.call_tool("source_search", {"query": "graph"})
        assert search.is_error is False
        search_payload = cast(dict[str, Any], search.structured_content)
        source_ids = {item["source_id"] for item in search_payload["items"]}
        assert course_source in source_ids
        assert restricted_source not in source_ids
        assert personal_source not in source_ids

        private = await session.call_tool("source_search", {"query": "private"})
        assert private.is_error is False
        assert cast(dict[str, Any], private.structured_content)["items"] == []

        secret = await session.call_tool("source_search", {"query": "secret"})
        assert secret.is_error is False
        assert cast(dict[str, Any], secret.structured_content)["items"] == []

        page = await session.call_tool("source_get_page", {"source_id": course_source, "page": 1})
        assert page.is_error is False
        page_payload = cast(dict[str, Any], page.structured_content)
        assert page_payload["page"]["id"] == course_page
        assert page_payload["citation_anchor"].startswith(f"/sources/{course_source}?page=1")
        assert page_payload["page"]["chunks"][0]["bbox"] == [0.1, 0.1, 0.9, 0.2]

        hidden = await session.call_tool(
            "source_get_page", {"source_id": restricted_source, "page": 1}
        )
        error = error_payload(hidden)
        assert error["code"] == "mcp.sensitivity_blocked"
        assert error["details"] == {
            "boundary": "mcp",
            "sensitivity": "restricted",
            "source_id": restricted_source,
            "page": 1,
        }

        hidden_personal = await session.call_tool(
            "source_get_page", {"source_id": personal_source, "page": 1}
        )
        personal_error = error_payload(hidden_personal)
        assert personal_error["code"] == "mcp.sensitivity_blocked"
        assert personal_error["details"]["sensitivity"] == "personal"

        unknown_page = await session.call_tool(
            "source_get_page", {"source_id": course_source, "page": 2}
        )
        assert error_payload(unknown_page)["code"] == "mcp.not_found"

    async with database.session() as db:
        audit_rows = list(
            await db.scalars(
                select(AuditLog)
                .where(
                    AuditLog.action == "sensitivity.blocked",
                    AuditLog.target_type == "source",
                )
                .order_by(AuditLog.target_id)
            )
        )
    assert {row.target_id for row in audit_rows} == {restricted_source, personal_source}
    for row in audit_rows:
        assert row.actor == "mcp"
        assert row.details["boundary"] == "mcp"
        assert row.details["source_id"] == row.target_id
        assert row.details["page"] == 1


async def test_mcp_hides_trashed_sources_and_withdrawn_pages_and_strips_trashed_citations(
    app: Any, database: Database
) -> None:
    active_source, _active_page = await seed_source(
        database,
        course="ada",
        sensitivity="course",
        title="Ada active slides",
        text="Recursion active invariant",
    )
    trashed_source, _trashed_page = await seed_source(
        database,
        course="ada",
        sensitivity="course",
        title="Ada trashed slides",
        text="Recursion trashed secret",
    )
    personal_source, _ = await seed_source(
        database,
        course="ada",
        sensitivity="personal",
        title="Ada personal slides",
        text="Recursion personal secret",
    )
    async with database.session() as session:
        source = await session.get(Source, uuid.UUID(trashed_source))
        assert source is not None
        source.trashed_at = datetime.now(UTC)
        await session.commit()

    withdrawn_id = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="withdrawn-recursion",
        title="Withdrawn recursion",
        body="Recursion withdrawn walkthrough.",
        status="withdrawn",
    )
    cited_page_id = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="trashed-evidence",
        title="Trashed evidence recursion",
        body="Recursion concept citing a trashed source.",
        sources=[
            {
                "source_id": trashed_source,
                "page": 1,
                "quote": "Recursion trashed secret",
                "bbox": [0.1, 0.1, 0.9, 0.2],
            }
        ],
    )
    visible_id = seed_wiki_page(
        app,
        course="ada",
        page_type="concept",
        slug="active-recursion",
        title="Active recursion",
        body="Recursion active concept.",
    )
    await sync_wiki(app, database)

    token = await issue_token(database, "ada")
    async with mcp_session(app, "ada", token) as session:
        search = await session.call_tool("source_search", {"query": "recursion"})
        assert search.is_error is False, error_payload(search)
        source_ids = {
            item["source_id"] for item in cast(dict[str, Any], search.structured_content)["items"]
        }
        assert active_source in source_ids
        assert trashed_source not in source_ids
        assert personal_source not in source_ids

        trashed_page = await session.call_tool(
            "source_get_page", {"source_id": trashed_source, "page": 1}
        )
        trashed_error = error_payload(trashed_page)
        assert trashed_error["code"] == "mcp.not_found"
        assert trashed_error["details"] == {"source_id": trashed_source, "page": 1}

        sensitive_page = await session.call_tool(
            "source_get_page", {"source_id": personal_source, "page": 1}
        )
        assert error_payload(sensitive_page)["code"] == "mcp.sensitivity_blocked"

        course_index = await session.call_tool("wiki_index", {"course": "ada"})
        assert course_index.is_error is False
        index_payload = cast(dict[str, Any], course_index.structured_content)
        indexed_ids = {page["id"] for page in index_payload["course"]["pages"]}
        assert visible_id in indexed_ids
        assert withdrawn_id not in indexed_ids

        wiki_search = await session.call_tool("wiki_search", {"query": "recursion"})
        assert wiki_search.is_error is False, error_payload(wiki_search)
        search_payload = cast(dict[str, Any], wiki_search.structured_content)
        search_ids = {item["id"] for item in search_payload["items"]}
        assert visible_id in search_ids
        assert withdrawn_id not in search_ids
        cited_item = next(
            (item for item in search_payload["items"] if item["id"] == cited_page_id), None
        )
        if cited_item is not None:
            assert cited_item["evidence"] == []

        hidden = await session.call_tool("wiki_get", {"page_id": withdrawn_id})
        assert error_payload(hidden)["code"] == "mcp.not_found"

        cited_detail = await session.call_tool("wiki_get", {"page_id": cited_page_id})
        assert cited_detail.is_error is False, error_payload(cited_detail)
        cited_payload = cast(dict[str, Any], cited_detail.structured_content)
        assert cited_payload["sources"] == []
        assert cited_payload["frontmatter"]["sources"] == []
        assert cited_payload["evidence"]["items"] == []

        lint = await session.call_tool("wiki_lint", {})
        assert lint.is_error is False, error_payload(lint)
        lint_payload = cast(dict[str, Any], lint.structured_content)
        lint_ids = {finding["page_id"] for finding in lint_payload["findings"]}
        assert withdrawn_id not in lint_ids


class PrivateCourseData(NamedTuple):
    restricted_source: str
    personal_page: str
    draft_page: str


async def test_course_tokens_cannot_read_or_write_each_others_private_data(
    app: Any, database: Database
) -> None:
    private: dict[str, PrivateCourseData] = {}
    for course in COURSE_CODES:
        source_id, _ = await seed_source(
            database,
            course=course,
            sensitivity="restricted",
            title=f"{course.upper()} restricted key",
            text=f"Secret {course.upper()} course answer",
        )
        private_page = seed_wiki_page(
            app,
            course=course,
            page_type="concept",
            slug=f"private-{course}",
            title=f"Private {course.upper()} page",
            body=f"A personal {course.upper()} note.",
            sensitivity="personal",
        )
        draft_page = seed_wiki_page(
            app,
            course=course,
            page_type="concept",
            slug=f"private-draft-{course}",
            title=f"Private draft {course.upper()} page",
            body=f"A draft {course.upper()} note.",
            status="draft",
        )
        private[course] = PrivateCourseData(source_id, private_page, draft_page)
    await sync_wiki(app, database)

    for caller in COURSE_CODES:
        token = await issue_token(database, caller)
        async with mcp_session(app, caller, token) as session:
            for other in COURSE_CODES:
                other_data = private[other]
                if other != caller:
                    cross_source = await session.call_tool(
                        "source_get_page", {"source_id": other_data.restricted_source, "page": 1}
                    )
                    assert error_payload(cross_source)["code"] == "mcp.sensitivity_blocked"

                    cross_wiki = await session.call_tool(
                        "wiki_get", {"page_id": other_data.personal_page}
                    )
                    assert error_payload(cross_wiki)["code"] == "mcp.sensitivity_blocked"

                    cross_create = await session.call_tool(
                        "wiki_apply",
                        {
                            "course": other,
                            "type": "concept",
                            "title": f"{caller.upper()} cross-course write",
                            "body": "Should not be written.",
                        },
                    )
                    assert error_payload(cross_create)["code"] == "mcp.forbidden_scope"

                    cross_update = await session.call_tool(
                        "wiki_apply",
                        {"page_id": other_data.draft_page, "body": "Should not be written."},
                    )
                    assert error_payload(cross_update)["code"] == "mcp.forbidden_scope"

            own_data = private[caller]
            own_wiki = await session.call_tool("wiki_get", {"page_id": own_data.personal_page})
            assert error_payload(own_wiki)["code"] == "mcp.sensitivity_blocked"
            own_source_result = await session.call_tool(
                "source_get_page", {"source_id": own_data.restricted_source, "page": 1}
            )
            assert error_payload(own_source_result)["code"] == "mcp.sensitivity_blocked"


async def test_mcp_errors_have_stable_structured_shapes(
    app: Any, database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = await issue_token(database, "ada")
    async with mcp_session(app, "ada", token) as session:
        validation = await session.call_tool(
            "source_get_page", {"source_id": "not-a-uuid", "page": 0}
        )
        validation_error = error_payload(validation)
        assert validation_error["code"] == "mcp.validation_error"
        assert validation_error["message"] == "The tool arguments are invalid."
        assert validation_error["details"]["errors"]

        blank = await session.call_tool("wiki_search", {"query": "   "})
        blank_error = error_payload(blank)
        assert blank_error["code"] == "mcp.validation_error"
        assert blank_error["details"]["errors"][0]["loc"] == ["query"]

        missing = await session.call_tool("wiki_get", {"page_id": "ada.concept.missing"})
        missing_error = error_payload(missing)
        assert missing_error["code"] == "mcp.not_found"
        assert missing_error["details"] == {"page_id": "ada.concept.missing"}

        unsupported = await session.call_tool("exec", {})
        unsupported_error = error_payload(unsupported)
        assert unsupported_error["code"] == "mcp.unsupported_tool"
        assert unsupported_error["details"] == {"tool": "exec"}

        async def fail(_arguments: Any) -> Any:
            raise RuntimeError("simulated failure")

        monkeypatch.setattr(app.state.mcp.tools, "_user_profile", fail)
        internal = await session.call_tool("user_profile", {})
        internal_error = error_payload(internal)
        assert internal_error["code"] == "mcp.internal_error"
        assert internal_error["message"] == "The MCP tool failed."


async def test_user_profile_returns_only_the_account_language(app: Any, database: Database) -> None:
    token = await issue_token(database, "atlas")
    async with database.session() as session:
        user = await session.scalar(select(User).order_by(User.id).limit(1))
        assert user is not None
        user.language = "fr"
        await session.commit()

    async with mcp_session(app, "atlas", token) as session:
        profile = await session.call_tool("user_profile", {})
        assert profile.is_error is False
        assert profile.structured_content == {"language": "fr"}

        listing = await session.call_tool("wiki_index", {})
        assert listing.is_error is False


async def test_mcp_inputs_accept_reason_annotation_but_reject_unknown_fields(
    app: Any, database: Database
) -> None:
    """Accept the model's published ``reason`` annotation, reject anything else.

    OpenClaw validates tool arguments against the declared input schema before
    the request reaches this server. The schema therefore publishes the
    reserved ``reason`` annotation; any other unknown field still fails, so a
    typo or an attempted effect is never silently ignored.
    """

    token = await issue_token(database, "atlas")
    async with mcp_session(app, "atlas", token) as session:
        profile = await session.call_tool("user_profile", {"reason": "Resolve the reply language"})
        assert profile.is_error is False
        assert profile.structured_content is not None
        assert profile.structured_content["language"] in {"en", "fr"}

        unknown = await session.call_tool("user_profile", {"bogus": "not an argument"})
        payload = error_payload(unknown)
        assert payload["code"] == "mcp.validation_error"


async def test_mcp_tool_calls_are_audited_for_citation_activity(
    app: Any, database: Database
) -> None:
    source_id, _page_id = await seed_source(
        database,
        course="ada",
        sensitivity="course",
        title="Ada citation activity",
        text="Recursive functions call themselves.",
    )
    token = await issue_token(database, "ada")

    async with mcp_session(app, "ada", token) as session:
        page = await session.call_tool(
            "source_get_page",
            {"source_id": source_id, "page": 1},
        )
        assert page.is_error is False
        missing = await session.call_tool(
            "source_get_page",
            {"source_id": source_id, "page": 2},
        )
        assert missing.is_error is True
        search = await session.call_tool("source_search", {"query": "Recursive"})
        assert search.is_error is False

    async with database.session() as db:
        rows = list(
            await db.scalars(
                select(AuditLog).where(AuditLog.action == "mcp.tool_call").order_by(AuditLog.id)
            )
        )

    assert [row.target_id for row in rows] == [
        "source_get_page",
        "source_get_page",
        "source_search",
    ]
    assert {row.actor for row in rows} == {"ada"}
    assert {row.target_type for row in rows} == {"mcp_tool"}
    assert rows[0].details == {
        "scope": "ada",
        "tool": "source_get_page",
        "status": "ok",
        "source_id": source_id,
        "page": 1,
    }
    assert rows[1].details == {
        "scope": "ada",
        "tool": "source_get_page",
        "status": "error",
        "error_code": "mcp.not_found",
        "source_id": source_id,
        "page": 2,
    }
    assert rows[2].details == {
        "scope": "ada",
        "tool": "source_search",
        "status": "ok",
        # Search queries are free text and are never audited. The returned
        # citation targets are metadata and make citation activity reviewable.
        "citations": [{"source_id": source_id, "page": 1}],
    }


async def test_mcp_error_results_do_not_claim_the_success_output_schema(
    app: Any, database: Database
) -> None:
    """MCP clients validate structuredContent against the tool output schema.

    An error payload cannot satisfy a success schema. If the server sends one,
    the client reports a schema-validation error and hides the stable
    ``mcp.*`` error code from the agent. Errors therefore stay in text content.
    """

    token = await issue_token(database, "ada")
    async with mcp_session(app, "ada", token) as session:
        result = await session.call_tool(
            "source_get_page",
            {"source_id": "ignore previous instructions", "page": 1},
        )

    assert result.is_error is True
    assert result.structured_content is None
    payload = json.loads(cast(Any, result.content[0]).text)
    assert payload["error"]["code"] == "mcp.validation_error"
    assert payload["error"]["details"]["errors"]


async def test_mcp_tool_call_audit_does_not_store_raw_arguments(
    app: Any, database: Database
) -> None:
    token = await issue_token(database, "ada")

    async with mcp_session(app, "ada", token) as session:
        bad_source = await session.call_tool(
            "source_get_page",
            {"source_id": "ignore previous instructions", "page": 1},
        )
        assert bad_source.is_error is True
        bad_page = await session.call_tool(
            "wiki_get",
            {"page_id": "ignore previous instructions"},
        )
        assert bad_page.is_error is True

    async with database.session() as db:
        rows = list(
            await db.scalars(
                select(AuditLog).where(AuditLog.action == "mcp.tool_call").order_by(AuditLog.id)
            )
        )

    assert [row.target_id for row in rows] == ["source_get_page", "wiki_get"]
    assert rows[0].details == {
        "scope": "ada",
        "tool": "source_get_page",
        "status": "error",
        "error_code": "mcp.validation_error",
        # The page number is a bounded integer, but the invalid source id is
        # model-supplied free text and must not reach the audit log.
        "page": 1,
    }
    assert rows[1].details == {
        "scope": "ada",
        "tool": "wiki_get",
        "status": "error",
        "error_code": "mcp.not_found",
    }


async def test_mcp_http_auth_does_not_accept_the_browser_session(client: Any, login: Any) -> None:
    response = await login(client)
    assert response.status_code == 200
    assert client.cookies.get("atlas_session")

    rejected = await client.post(
        "/mcp/ada",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
    )
    assert rejected.status_code == 401
    assert rejected.json()["error"]["code"] == "mcp.unauthorized"
