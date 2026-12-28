"""Per-key rate limiting and the external audit trail."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx2
import pytest

from atlas.config import Settings
from atlas.db import Database
from atlas.friend_limits import TokenBucketLimiter
from tests.test_friend_mcp import issue_friend_key, post_jsonrpc
from tests.test_oauth import audit_rows, obtain_tokens, refresh


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(app: Any) -> Clock:
    clock = Clock()
    app.state.friend_rate_limiter = TokenBucketLimiter(clock=clock)
    return clock


@pytest.fixture
async def http(app: Any) -> AsyncIterator[httpx2.AsyncClient]:
    app.state.oauth_limiter.reset()
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


async def call_tool(
    http: httpx2.AsyncClient, token: str, name: str = "wiki_index"
) -> httpx2.Response:
    return await http.post(
        "/mcp",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
        },
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": {}},
        },
    )


async def test_default_limit_is_sixty_a_minute(
    app: Any, database: Database, clock: Clock, settings: Settings
) -> None:
    assert settings.friend_rate_limit_per_minute == 60


async def test_limit_is_per_key_shared_by_its_credentials_and_refills(
    app: Any,
    http: httpx2.AsyncClient,
    database: Database,
    clock: Clock,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "friend_rate_limit_per_minute", 3)
    _, key = await issue_friend_key(database, label="Alice")
    _, other = await issue_friend_key(database, label="Bob")
    tokens, client_id = await obtain_tokens(http, database, key)
    for token in (key, tokens["access_token"], key):
        assert (await call_tool(http, token)).status_code == 200

    for token in (key, tokens["access_token"]):
        limited = await call_tool(http, token)
        assert limited.status_code == 429
        assert limited.headers["retry-after"] == "20"
        assert limited.json()["error"]["code"] == "mcp.rate_limited"
    assert (await call_tool(http, other)).status_code == 200

    clock.now += 20
    assert (await call_tool(http, key)).status_code == 200
    assert (await call_tool(http, key)).status_code == 429

    denied = [
        r for r in await audit_rows(database) if r.details.get("error_code") == "mcp.rate_limited"
    ]
    assert {r.details["auth_type"] for r in denied} == {"api_key", "oauth"}
    assert all(r.action == "mcp.tool_call" and r.target_id == "wiki_index" for r in denied)
    assert all(r.details["key_label"] == "Alice" for r in denied)
    assert any(r.details.get("oauth_client") == client_id for r in denied)


async def test_rejected_credentials_are_audited_without_the_credential(
    app: Any, database: Database
) -> None:
    app.state.oauth_limiter.reset()
    assert (await post_jsonrpc(app, "/mcp")).status_code == 401
    assert await audit_rows(database) == []  # the normal discovery request
    for _ in range(15):
        response = await post_jsonrpc(
            app, "/mcp", headers={"Authorization": "Bearer atlas_at_stolen-value"}
        )
        assert response.status_code == 401
    rows = await audit_rows(database)
    assert len(rows) == 10  # one address cannot flood the log
    assert rows[0].action == "mcp.auth_failed"
    assert rows[0].details["credential"] == "oauth"
    assert rows[0].details["error_code"] == "mcp.unauthorized"
    assert "stolen-value" not in json.dumps([[r.actor, r.target_id, r.details] for r in rows])


async def test_token_endpoint_failures_are_audited(
    http: httpx2.AsyncClient, database: Database
) -> None:
    _, key = await issue_friend_key(database)
    _, client_id = await obtain_tokens(http, database, key)
    assert (await refresh(http, client_id, "atlas_rt_stolen")).status_code == 400
    assert (await refresh(http, "atlas_rt_pasted-wrongly", "x")).status_code == 401
    rows = [r for r in await audit_rows(database) if r.action == "oauth.token_denied"]
    assert [r.details["error_code"] for r in rows] == ["invalid_grant", "invalid_client"]
    assert rows[0].details["oauth_client"] == client_id
    assert "stolen" not in json.dumps([r.details for r in rows])
    assert "pasted" not in json.dumps([[r.target_id, r.details] for r in rows])


async def test_caller_chosen_tool_names_are_bounded_and_redacted(
    http: httpx2.AsyncClient, database: Database, clock: Clock
) -> None:
    _, key = await issue_friend_key(database)
    for name in (f"leak {key}", "x" * 1000):
        assert (await call_tool(http, key, name)).status_code == 200
    rows = [r for r in await audit_rows(database) if r.action == "mcp.tool_call"]
    assert len(rows) == 2
    assert all(len(r.target_id) <= 100 and r.details["status"] == "error" for r in rows)
    assert key not in json.dumps([[r.target_id, r.details] for r in rows])


async def test_audit_failure_changes_no_outcome(
    http: httpx2.AsyncClient,
    database: Database,
    clock: Clock,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fail(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("audit down")

    monkeypatch.setattr("atlas.friend_mcp._audit_write", fail)
    monkeypatch.setattr(settings, "friend_rate_limit_per_minute", 1)
    _, key = await issue_friend_key(database)
    assert (await call_tool(http, key)).status_code == 200
    assert (await call_tool(http, key)).status_code == 429
    assert (await call_tool(http, "wrong")).status_code == 401
