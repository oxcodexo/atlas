"""OAuth 2.1 authorization server contract tests (public HTTP and MCP seam)."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import httpx2
import pytest
from sqlalchemy import select, text

from atlas.config import Settings
from atlas.db import Database
from atlas.friend_keys import revoke_friend_key, update_friend_key
from atlas.models import AuditLog
from atlas.oauth import create_client, list_connections, revoke_connection
from tests.test_friend_mcp import friend_client, issue_friend_key, post_jsonrpc

REDIRECT = "https://client.example/callback"


@pytest.fixture
async def http(app: Any) -> AsyncIterator[httpx2.AsyncClient]:
    app.state.oauth_limiter.reset()
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


async def register(database: Database, *, confidential: bool = False) -> tuple[str, str | None]:
    async with database.session() as session:
        row, secret = await create_client(
            session,
            name="Test client",
            redirect_uris=[REDIRECT],
            confidential=confidential,
            actor="student",
        )
        return row.client_id, secret


def pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    return verifier, base64.urlsafe_b64encode(digest).decode().rstrip("=")


def authorize_params(client_id: str, challenge: str, **extra: str) -> dict[str, str]:
    return {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": REDIRECT,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": "xyz",
        **extra,
    }


def hidden_fields(html: str) -> dict[str, str]:
    pairs = re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)">', html)
    return {name: value.replace("&amp;", "&") for name, value in pairs}


async def consent(http: httpx2.AsyncClient, params: dict[str, str], key: str) -> httpx2.Response:
    page = await http.get("/authorize", params=params)
    assert page.status_code == 200, page.text
    return await http.post("/consent", data={**hidden_fields(page.text), "api_key": key})


async def approve(
    http: httpx2.AsyncClient, params: dict[str, str], key: str, decision: str = "approve"
) -> dict[str, str]:
    review = await consent(http, params, key)
    assert review.status_code == 200, review.text
    done = await http.post("/consent", data={**hidden_fields(review.text), "decision": decision})
    assert done.status_code == 303, done.text
    location = urlsplit(done.headers["location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == REDIRECT
    return {name: values[0] for name, values in parse_qs(location.query).items()}


def token_form(client_id: str, code: str, verifier: str) -> dict[str, str]:
    return {
        "grant_type": "authorization_code",
        "client_id": client_id,
        "code": code,
        "redirect_uri": REDIRECT,
        "code_verifier": verifier,
    }


async def obtain_token(http: httpx2.AsyncClient, database: Database, key: str) -> tuple[str, str]:
    client_id, _ = await register(database)
    verifier, challenge = pkce()
    result = await approve(http, authorize_params(client_id, challenge), key)
    response = await http.post("/token", data=token_form(client_id, result["code"], verifier))
    assert response.status_code == 200, response.text
    return response.json()["access_token"], client_id


async def mcp_status(app: Any, token: str) -> int:
    response = await post_jsonrpc(app, "/mcp", headers={"Authorization": f"Bearer {token}"})
    return response.status_code


async def test_metadata_advertises_only_what_exists(
    http: httpx2.AsyncClient, settings: Settings
) -> None:
    issuer = settings.auth_origin
    for path in (
        "/.well-known/oauth-protected-resource/mcp",
        "/.well-known/oauth-protected-resource",
    ):
        resource = (await http.get(path)).json()
        assert resource["resource"] == f"{settings.mcp_origin}/mcp"
        assert resource["authorization_servers"] == [issuer]
    for path in (
        "/.well-known/oauth-authorization-server",
        "/.well-known/openid-configuration",
    ):
        meta = (await http.get(path)).json()
        assert meta["issuer"] == issuer
        assert meta["authorization_endpoint"] == f"{issuer}/authorize"
        assert meta["token_endpoint"] == f"{issuer}/token"
        assert meta["response_types_supported"] == ["code"]
        assert meta["grant_types_supported"] == ["authorization_code", "refresh_token"]
        assert meta["code_challenge_methods_supported"] == ["S256"]
        assert meta["authorization_response_iss_parameter_supported"] is True
        assert "ada" in meta["scopes_supported"]
        assert "revocation_endpoint" not in meta


async def test_unvalidated_redirects_are_never_followed(
    http: httpx2.AsyncClient, database: Database
) -> None:
    client_id, _ = await register(database)
    _, challenge = pkce()
    good = authorize_params(client_id, challenge)
    for bad in (
        {**good, "client_id": "nobody"},
        {**good, "redirect_uri": f"{REDIRECT}/extra"},
        {**good, "redirect_uri": "https://evil.example/callback"},
    ):
        response = await http.get("/authorize", params=bad)
        assert response.status_code == 400
        assert "location" not in response.headers


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"code_challenge_method": "plain"}, "invalid_request"),
        ({"code_challenge": ""}, "invalid_request"),
        ({"response_type": "token"}, "unsupported_response_type"),
        ({"resource": "https://other.example/mcp"}, "invalid_target"),
        ({"scope": "admin"}, "invalid_scope"),
    ],
)
async def test_invalid_requests_return_errors_to_the_validated_redirect(
    http: httpx2.AsyncClient,
    database: Database,
    settings: Settings,
    change: dict[str, str],
    error: str,
) -> None:
    client_id, _ = await register(database)
    _, challenge = pkce()
    response = await http.get(
        "/authorize", params={**authorize_params(client_id, challenge), **change}
    )
    assert response.status_code == 303
    query = parse_qs(urlsplit(response.headers["location"]).query)
    assert query["error"] == [error]
    assert query["state"] == ["xyz"]
    assert query["iss"] == [settings.auth_origin]


async def test_consent_shows_the_grant_then_issues_a_working_token(
    app: Any, http: httpx2.AsyncClient, database: Database, settings: Settings
) -> None:
    _, key = await issue_friend_key(database, label="Alice", courses=("ada", "codd"))
    client_id, _ = await register(database)
    verifier, challenge = pkce()
    params = authorize_params(client_id, challenge, resource=f"{settings.mcp_origin}/mcp")

    review = await consent(http, params, key)
    assert "Alice" in review.text
    assert "ADA" in review.text and "CODD" in review.text and "EULER" not in review.text
    assert key not in review.text

    result = await approve(http, params, key)
    assert result["state"] == "xyz"
    assert result["iss"] == settings.auth_origin
    response = await http.post("/token", data=token_form(client_id, result["code"], verifier))
    body = response.json()
    assert response.headers["cache-control"] == "no-store"
    assert body["token_type"] == "Bearer"
    assert body["expires_in"] == 3600
    assert body["scope"] == "ada codd"
    token = body["access_token"]

    async with friend_client(app, token) as client:
        tools = await client.list_tools()
        await client.call_tool("wiki_index", {})
    assert len(tools.tools) == 5

    async with database.session() as session:
        rows = list(await session.scalars(select(AuditLog)))
        stored = (
            (
                await session.execute(
                    text(
                        "select row_to_json(c)::text from oauth_authorization_codes c "
                        "union all select row_to_json(t)::text from oauth_access_tokens t"
                    )
                )
            )
            .scalars()
            .all()
        )
    calls = [r for r in rows if r.action == "mcp.tool_call" and r.actor == "friend:Alice"]
    assert calls[-1].details["oauth_client"] == client_id
    assert calls[-1].details["auth_type"] == "oauth"
    logged = json.dumps([r.details for r in rows]) + "".join(stored)
    for secret_value in (key, token, result["code"], verifier):
        assert secret_value not in logged


async def test_denial_redirects_with_access_denied(
    http: httpx2.AsyncClient, database: Database
) -> None:
    _, key = await issue_friend_key(database)
    client_id, _ = await register(database)
    _, challenge = pkce()
    result = await approve(http, authorize_params(client_id, challenge), key, "deny")
    assert result["error"] == "access_denied"
    assert "code" not in result


async def test_bad_keys_and_forged_consent_are_refused(
    http: httpx2.AsyncClient, database: Database
) -> None:
    key_id, key = await issue_friend_key(database)
    client_id, _ = await register(database)
    _, challenge = pkce()
    params = authorize_params(client_id, challenge)

    wrong = await consent(http, params, "atlas_fk_wrong")
    assert wrong.status_code == 400
    assert "not valid" in wrong.text
    assert "location" not in wrong.headers

    page = await http.get("/authorize", params=params)
    fields = hidden_fields(page.text)
    forged = await http.post("/consent", data={**fields, "csrf_token": "forged", "api_key": key})
    assert forged.status_code == 403
    cross_site = await http.post(
        "/consent",
        data={**fields, "api_key": key},
        headers={"Origin": "https://evil.example"},
    )
    assert cross_site.status_code == 403
    unreviewed = await http.post("/consent", data={**fields, "decision": "approve"})
    assert unreviewed.status_code == 400

    review = await consent(http, params, key)
    async with database.session() as session:
        await revoke_friend_key(session, key_id, actor="student")
    late = await http.post("/consent", data={**hidden_fields(review.text), "decision": "approve"})
    assert late.status_code == 400
    assert "location" not in late.headers


async def test_consent_submissions_are_rate_limited(
    http: httpx2.AsyncClient, database: Database, settings: Settings
) -> None:
    client_id, _ = await register(database)
    _, challenge = pkce()
    params = authorize_params(client_id, challenge)
    for _ in range(settings.oauth_consent_max_attempts):
        assert (await consent(http, params, "atlas_fk_wrong")).status_code == 400
    limited = await consent(http, params, "atlas_fk_wrong")
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) > 0


async def test_consent_decision_submissions_are_rate_limited(
    http: httpx2.AsyncClient, database: Database, settings: Settings
) -> None:
    client_id, _ = await register(database)
    _, challenge = pkce()
    page = await http.get("/authorize", params=authorize_params(client_id, challenge))
    fields = hidden_fields(page.text)
    for _ in range(settings.oauth_consent_max_attempts):
        response = await http.post("/consent", data={**fields, "decision": "approve"})
        assert response.status_code == 400
    limited = await http.post("/consent", data={**fields, "decision": "approve"})
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) > 0


async def test_codes_are_single_use_bound_and_expiring(
    app: Any,
    http: httpx2.AsyncClient,
    database: Database,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, key = await issue_friend_key(database)
    client_id, _ = await register(database)
    other_id, _ = await register(database)
    verifier, challenge = pkce()
    code = (await approve(http, authorize_params(client_id, challenge), key))["code"]
    good = token_form(client_id, code, verifier)

    for bad, error in (
        ({**good, "code_verifier": pkce()[0]}, "invalid_grant"),
        ({**good, "client_id": other_id}, "invalid_grant"),
        ({**good, "redirect_uri": "https://client.example/other"}, "invalid_grant"),
        ({**good, "resource": "https://other.example/mcp"}, "invalid_target"),
        ({**good, "grant_type": "password"}, "unsupported_grant_type"),
    ):
        response = await http.post("/token", data=bad)
        assert response.status_code == 400, bad
        assert response.json()["error"] == error

    first = await http.post("/token", data=good)
    assert first.status_code == 200
    token = first.json()["access_token"]
    assert await mcp_status(app, token) == 200
    replay = await http.post("/token", data=good)
    assert replay.json()["error"] == "invalid_grant"
    # A replayed code means it leaked, so what it issued stops working.
    assert await mcp_status(app, token) == 401

    monkeypatch.setattr(settings, "oauth_code_seconds", -1)
    expired = (await approve(http, authorize_params(client_id, challenge), key))["code"]
    response = await http.post("/token", data=token_form(client_id, expired, verifier))
    assert response.json()["error"] == "invalid_grant"


async def test_confidential_clients_must_authenticate(
    http: httpx2.AsyncClient, database: Database
) -> None:
    _, key = await issue_friend_key(database)
    client_id, client_secret = await register(database, confidential=True)
    assert client_secret
    verifier, challenge = pkce()
    code = (await approve(http, authorize_params(client_id, challenge), key))["code"]
    form = token_form(client_id, code, verifier)
    missing = await http.post("/token", data=form)
    assert missing.status_code == 401
    assert missing.json()["error"] == "invalid_client"
    ok = await http.post("/token", data={**form, "client_secret": client_secret})
    assert ok.status_code == 200


@pytest.mark.parametrize("ending", ["revoke_key", "expire_key", "revoke_grant", "expire_token"])
async def test_access_ends_immediately(
    app: Any,
    http: httpx2.AsyncClient,
    database: Database,
    ending: str,
) -> None:
    key_id, key = await issue_friend_key(database)
    token, _ = await obtain_token(http, database, key)
    assert await mcp_status(app, token) == 200
    async with database.session() as session:
        if ending == "revoke_key":
            await revoke_friend_key(session, key_id, actor="student")
        elif ending == "expire_key":
            await update_friend_key(
                session,
                key_id,
                expires_at=__import__("datetime").datetime(2020, 1, 1),
                actor="student",
            )
        elif ending == "revoke_grant":
            [connection] = await list_connections(session, key_id)
            await revoke_connection(session, key_id, connection["id"], actor="student")
        else:
            await session.execute(
                text("update oauth_access_tokens set expires_at = now() - interval '1 second'")
            )
            await session.commit()
    assert await mcp_status(app, token) == 401


async def test_extending_expired_key_does_not_revive_tokens_or_connections(
    app: Any, http: httpx2.AsyncClient, database: Database
) -> None:
    key_id, key = await issue_friend_key(database, courses=("ada", "codd"))
    tokens, client_id = await obtain_tokens(http, database, key)
    assert await mcp_status(app, tokens["access_token"]) == 200

    async with database.session() as session:
        await update_friend_key(session, key_id, expires_at=datetime(2020, 1, 1), actor="student")
    assert await mcp_status(app, tokens["access_token"]) == 401
    denied = await refresh(http, client_id, tokens["refresh_token"])
    assert denied.status_code == 400
    assert denied.json()["error"] == "invalid_grant"
    async with database.session() as session:
        [connection] = await list_connections(session, key_id)
    assert connection["status"] == "revoked"

    async with database.session() as session:
        await update_friend_key(session, key_id, expires_at=datetime(2099, 1, 1), actor="student")
    # The direct key works again, but old OAuth credentials stay permanently dead.
    assert await mcp_status(app, key) == 200
    assert await mcp_status(app, tokens["access_token"]) == 401
    denied = await refresh(http, client_id, tokens["refresh_token"])
    assert denied.status_code == 400
    assert denied.json()["error"] == "invalid_grant"
    async with database.session() as session:
        [connection] = await list_connections(session, key_id)
    assert connection["status"] == "revoked"


async def test_naturally_expired_key_revokes_tokens_permanently(
    app: Any,
    http: httpx2.AsyncClient,
    database: Database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key_id, key = await issue_friend_key(
        database, courses=("ada",), expires_at=datetime.now(UTC) + timedelta(hours=1)
    )
    tokens, client_id = await obtain_tokens(http, database, key)
    assert await mcp_status(app, tokens["access_token"]) == 200

    later = datetime.now(UTC) + timedelta(hours=2)
    monkeypatch.setattr("atlas.friend_keys.utcnow", lambda: later)
    assert await mcp_status(app, tokens["access_token"]) == 401
    denied = await refresh(http, client_id, tokens["refresh_token"])
    assert denied.status_code == 400
    assert denied.json()["error"] == "invalid_grant"
    async with database.session() as session:
        [connection] = await list_connections(session, key_id)
    assert connection["status"] == "revoked"

    monkeypatch.undo()
    # Even after the expiry is extended, the old access and refresh tokens stay dead.
    async with database.session() as session:
        await update_friend_key(session, key_id, expires_at=datetime(2099, 1, 1), actor="student")
    assert await mcp_status(app, key) == 200
    assert await mcp_status(app, tokens["access_token"]) == 401
    denied = await refresh(http, client_id, tokens["refresh_token"])
    assert denied.status_code == 400


async def test_token_courses_follow_narrowing_but_not_widening(
    app: Any, http: httpx2.AsyncClient, database: Database
) -> None:
    key_id, key = await issue_friend_key(database, courses=("ada", "codd"))
    token, _ = await obtain_token(http, database, key)

    async def allowed(course: str) -> bool:
        async with friend_client(app, token) as client:
            return not (await client.call_tool("wiki_index", {"course": course})).is_error

    async with database.session() as session:
        await update_friend_key(session, key_id, course_scopes=["codd", "euler"], actor="student")
    assert await allowed("codd")
    assert not await allowed("ada")
    assert not await allowed("euler")


async def obtain_tokens(
    http: httpx2.AsyncClient, database: Database, key: str, *, scope: str | None = None
) -> tuple[dict[str, Any], str]:
    client_id, _ = await register(database)
    verifier, challenge = pkce()
    extra = {"scope": scope} if scope else {}
    result = await approve(http, authorize_params(client_id, challenge, **extra), key)
    response = await http.post("/token", data=token_form(client_id, result["code"], verifier))
    assert response.status_code == 200, response.text
    return response.json(), client_id


async def refresh(
    http: httpx2.AsyncClient, client_id: str, token: str, **extra: str
) -> httpx2.Response:
    form = {"grant_type": "refresh_token", "client_id": client_id, "refresh_token": token}
    return await http.post("/token", data={**form, **extra})


async def audit_rows(database: Database) -> list[AuditLog]:
    async with database.session() as session:
        return list(await session.scalars(select(AuditLog)))


async def test_refresh_rotates_and_reuse_kills_the_connection(
    app: Any, http: httpx2.AsyncClient, database: Database
) -> None:
    _, key = await issue_friend_key(database, label="Alice")
    first, client_id = await obtain_tokens(http, database, key)
    other, other_client = await obtain_tokens(http, database, key)

    response = await refresh(http, client_id, first["refresh_token"])
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    second = response.json()
    assert second["refresh_token"] != first["refresh_token"]
    assert second["access_token"] != first["access_token"]
    assert second["expires_in"] == 3600
    assert await mcp_status(app, second["access_token"]) == 200

    replay = await refresh(http, client_id, first["refresh_token"])
    assert replay.status_code == 400
    assert replay.json()["error"] == "invalid_grant"
    assert await mcp_status(app, second["access_token"]) == 401
    assert await mcp_status(app, first["access_token"]) == 401
    assert (await refresh(http, client_id, second["refresh_token"])).status_code == 400
    # The key's other connection and the key itself are untouched.
    assert await mcp_status(app, other["access_token"]) == 200
    assert (await refresh(http, other_client, other["refresh_token"])).status_code == 200
    assert await mcp_status(app, key) == 200

    rows = await audit_rows(database)
    for action in ("oauth.token_refreshed", "oauth.refresh_reuse"):
        row = next(r for r in rows if r.action == action)
        assert row.details["key_label"] == "Alice"
        assert row.details["oauth_client"] in (client_id, other_client)
    logged = json.dumps([r.details for r in rows])
    for tokens in (first, second, other):
        assert tokens["refresh_token"] not in logged
        assert tokens["access_token"] not in logged


async def test_refresh_is_bound_to_client_resource_and_lifetime(
    http: httpx2.AsyncClient,
    database: Database,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, key = await issue_friend_key(database)
    tokens, client_id = await obtain_tokens(http, database, key)
    stranger, _ = await register(database)
    token = tokens["refresh_token"]
    for response, error in (
        (await refresh(http, stranger, token), "invalid_grant"),
        (await refresh(http, client_id, "atlas_rt_wrong"), "invalid_grant"),
        (await refresh(http, client_id, token, resource="https://x.example"), "invalid_target"),
        (await refresh(http, client_id, token, scope="berners admin"), "invalid_scope"),
    ):
        assert response.status_code == 400
        assert response.json()["error"] == error
    # None of those consumed the token.
    monkeypatch.setattr(settings, "oauth_refresh_token_seconds", -1)
    rotated = await refresh(http, client_id, token)
    assert rotated.status_code == 200
    expired = await refresh(http, client_id, rotated.json()["refresh_token"])
    assert expired.json()["error"] == "invalid_grant"


async def test_refresh_follows_narrowing_and_never_widens(
    app: Any, http: httpx2.AsyncClient, database: Database
) -> None:
    key_id, key = await issue_friend_key(database, courses=("ada", "codd"))
    tokens, client_id = await obtain_tokens(http, database, key)

    async def rotate(token: str) -> dict[str, Any]:
        response = await refresh(http, client_id, token)
        assert response.status_code == 200, response.text
        return response.json()

    async def change(courses: list[str]) -> None:
        async with database.session() as session:
            await update_friend_key(session, key_id, course_scopes=courses, actor="student")

    await change(["codd", "euler"])
    # A refresh cannot request a course the live key no longer grants.
    denied = await refresh(http, client_id, tokens["refresh_token"], scope="ada")
    assert denied.status_code == 400
    assert denied.json()["error"] == "invalid_scope"
    # Omitting scope keeps working with the live-narrowed effective courses.
    narrowed = await rotate(tokens["refresh_token"])
    assert narrowed["scope"] == "codd"
    await change(["ada", "codd", "euler"])
    restored = await rotate(narrowed["refresh_token"])
    assert restored["scope"] == "ada codd"
    # Reauthorizing is what picks up the new course.
    again, _ = await obtain_tokens(http, database, key)
    assert again["scope"] == "ada euler codd"


@pytest.mark.parametrize("ending", ["revoke_key", "expire_key", "revoke_connection"])
async def test_ending_access_also_ends_refresh(
    http: httpx2.AsyncClient, database: Database, ending: str
) -> None:
    key_id, key = await issue_friend_key(database)
    tokens, client_id = await obtain_tokens(http, database, key)
    async with database.session() as session:
        if ending == "revoke_key":
            await revoke_friend_key(session, key_id, actor="student")
        elif ending == "expire_key":
            await update_friend_key(
                session, key_id, expires_at=datetime(2020, 1, 1), actor="student"
            )
        else:
            [connection] = await list_connections(session, key_id)
            await revoke_connection(session, key_id, connection["id"], actor="student")
    response = await refresh(http, client_id, tokens["refresh_token"])
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_grant"


async def test_owner_lists_and_revokes_one_connection(
    app: Any,
    http: httpx2.AsyncClient,
    client: httpx.AsyncClient,
    login: Any,
    database: Database,
) -> None:
    key_id, key = await issue_friend_key(database, label="Alice", courses=("ada", "codd"))
    other_key, _ = await issue_friend_key(database, label="Bob")
    first, first_client = await obtain_tokens(http, database, key)
    second, _ = await obtain_tokens(http, database, key)
    assert await mcp_status(app, first["access_token"]) == 200
    base = f"/api/friend-keys/{key_id}/connections"
    assert (await client.get(base)).status_code == 401

    signed_in = await login(client)
    csrf = {"X-CSRF-Token": signed_in.json()["csrf_token"]}
    listed = await client.get(base)
    assert listed.status_code == 200
    items = {item["client_id"]: item for item in listed.json()["items"]}
    mine = items[first_client]
    assert len(items) == 2
    assert mine["client_name"] == "Test client"
    assert mine["course_scopes"] == ["ada", "codd"]
    assert mine["status"] == "active"
    assert mine["created_at"] and mine["last_used_at"]
    for tokens in (first, second):
        assert tokens["access_token"] not in listed.text
        assert tokens["refresh_token"] not in listed.text
    keys = (await client.get("/api/friend-keys")).json()["items"]
    assert {k["label"]: k["active_connections"] for k in keys} == {"Alice": 2, "Bob": 0}

    target = f"{base}/{mine['id']}/revoke"
    assert (await client.post(target)).status_code == 403
    foreign = f"/api/friend-keys/{other_key}/connections/{mine['id']}/revoke"
    assert (await client.post(foreign, headers=csrf)).status_code == 404
    revoked = await client.post(target, headers=csrf)
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"
    assert await mcp_status(app, first["access_token"]) == 401
    assert await mcp_status(app, second["access_token"]) == 200
    assert await mcp_status(app, key) == 200

    row = next(r for r in await audit_rows(database) if r.action == "oauth.connection_revoke")
    assert row.details["key_label"] == "Alice"
    assert row.details["oauth_client"] == first_client
