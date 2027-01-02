"""Single internal MCP token: API, MCP path scope, CLI, and audit contract."""

from __future__ import annotations

import json

import httpx
import pytest
from sqlalchemy import select

from atlas.cli import _print_token_status, _revoke_token, _rotate_tokens, main
from atlas.db import Database
from atlas.mcp_tokens import (
    INTERNAL_TOKEN_ENV,
    INTERNAL_TOKEN_PREFIX,
    resolve_token_scope,
)
from atlas.models import AuditLog, McpToken, User
from atlas.scopes import MCP_OWNER_SCOPE, MCP_SCOPES
from atlas.security import Security
from tests.conftest import TEST_PASSWORD
from tests.test_mcp import error_payload, issue_token, mcp_session, post_jsonrpc
from tests.test_sources import authenticate


async def test_internal_mcp_token_endpoints_require_an_owner_session(
    client: httpx.AsyncClient,
) -> None:
    listing = await client.get("/api/internal-mcp-token")
    assert listing.status_code == 401
    assert listing.json()["error"]["code"] == "auth.unauthenticated"

    rotated = await client.post("/api/internal-mcp-token/rotate")
    assert rotated.status_code in (401, 403)
    revoked = await client.post("/api/internal-mcp-token/revoke")
    assert revoked.status_code in (401, 403)


async def test_internal_mcp_token_mutations_require_csrf(
    client: httpx.AsyncClient,
    login,
) -> None:
    assert (await login(client)).status_code == 200
    headers = {"X-CSRF-Token": client.cookies.get("atlas_csrf")}

    no_csrf = await client.post("/api/internal-mcp-token/rotate")
    assert no_csrf.status_code == 403
    assert no_csrf.json()["error"]["code"] == "auth.csrf_invalid"

    bad_csrf = await client.post(
        "/api/internal-mcp-token/rotate",
        headers={"X-CSRF-Token": "tampered"},
    )
    assert bad_csrf.status_code == 403
    assert bad_csrf.json()["error"]["code"] == "auth.csrf_invalid"

    no_revoke_csrf = await client.post("/api/internal-mcp-token/revoke")
    assert no_revoke_csrf.status_code == 403
    assert no_revoke_csrf.json()["error"]["code"] == "auth.csrf_invalid"

    # The rejected mutations never created a token.
    status = await client.get("/api/internal-mcp-token", headers=headers)
    assert status.status_code == 200
    assert status.json()["configured"] is False


async def test_non_owner_cannot_manage_the_internal_mcp_token(
    client: httpx.AsyncClient,
    database: Database,
    settings,
    login,
) -> None:
    async with database.session() as session:
        session.add(
            User(
                username="not-the-owner",
                password_hash=Security(settings).hash_password(TEST_PASSWORD),
            )
        )
        await session.commit()

    assert (await login(client, username="not-the-owner")).status_code == 200
    headers = {"X-CSRF-Token": client.cookies.get("atlas_csrf")}

    listing = await client.get("/api/internal-mcp-token")
    assert listing.status_code == 403
    assert listing.json()["error"]["code"] == "auth.owner_required"

    rotated = await client.post("/api/internal-mcp-token/rotate", headers=headers)
    assert rotated.status_code == 403
    assert rotated.json()["error"]["code"] == "auth.owner_required"

    revoked = await client.post("/api/internal-mcp-token/revoke", headers=headers)
    assert revoked.status_code == 403
    assert revoked.json()["error"]["code"] == "auth.owner_required"


async def test_rotate_status_revoke_lifecycle_shows_secret_once_and_audits(
    client: httpx.AsyncClient,
    database: Database,
    login,
) -> None:
    headers = await authenticate(client, login)

    initial = await client.get("/api/internal-mcp-token")
    assert initial.status_code == 200
    initial_body = initial.json()
    assert initial_body["scope"] == "all"
    assert initial_body["configured"] is False
    assert initial_body["status"] == "unconfigured"
    assert initial_body["env_var"] == INTERNAL_TOKEN_ENV
    assert initial_body["scopes"] == list(MCP_SCOPES)
    assert initial_body["secret_masked"] is None
    assert "secret" not in initial_body

    rotated = await client.post("/api/internal-mcp-token/rotate", headers=headers)
    assert rotated.status_code == 200, rotated.text
    first_body = rotated.json()
    first_secret = first_body["secret"]
    assert first_secret.startswith(INTERNAL_TOKEN_PREFIX)
    assert first_body["configured"] is True
    assert first_body["status"] == "active"
    assert first_body["secret_masked"] != first_secret
    assert first_secret not in rotated.text.replace(first_secret, "", 1)
    assert Security.token_hash(first_secret) not in rotated.text
    assert first_body["created_at"] is not None
    assert first_body["revoked_at"] is None

    async with database.session() as session:
        row = await session.get(McpToken, MCP_OWNER_SCOPE)
        assert row is not None
        assert row.token_hash == Security.token_hash(first_secret)
        assert first_secret not in row.token_hash
        assert await resolve_token_scope(session, first_secret) == MCP_OWNER_SCOPE

    listed = await client.get("/api/internal-mcp-token")
    assert listed.status_code == 200
    listed_body = listed.json()
    assert listed_body["configured"] is True
    assert listed_body["status"] == "active"
    assert listed_body["secret_masked"] == first_body["secret_masked"]
    assert first_secret not in listed.text
    assert "secret" not in listed_body

    rotated_again = await client.post("/api/internal-mcp-token/rotate", headers=headers)
    assert rotated_again.status_code == 200
    second_body = rotated_again.json()
    second_secret = second_body["secret"]
    assert second_secret != first_secret
    assert second_body["rotated_at"] is not None
    assert second_body["created_at"] == first_body["created_at"]

    async with database.session() as session:
        assert await resolve_token_scope(session, first_secret) is None
        assert await resolve_token_scope(session, second_secret) == MCP_OWNER_SCOPE

    revoked = await client.post("/api/internal-mcp-token/revoke", headers=headers)
    assert revoked.status_code == 200
    revoked_body = revoked.json()
    assert revoked_body["status"] == "revoked"
    assert revoked_body["revoked_at"] is not None
    assert "secret" not in revoked_body
    assert second_secret not in revoked.text

    async with database.session() as session:
        assert await resolve_token_scope(session, second_secret) is None

    again = await client.post("/api/internal-mcp-token/revoke", headers=headers)
    assert again.status_code == 200
    assert again.json()["revoked_at"] == revoked_body["revoked_at"]

    reissued = await client.post("/api/internal-mcp-token/rotate", headers=headers)
    assert reissued.status_code == 200
    third_body = reissued.json()
    third_secret = third_body["secret"]
    assert third_body["status"] == "active"
    assert third_body["revoked_at"] is None
    assert third_secret != second_secret

    async with database.session() as session:
        rows = list(
            await session.scalars(
                select(AuditLog).where(AuditLog.target_type == "mcp_token").order_by(AuditLog.id)
            )
        )
    assert [row.action for row in rows] == [
        "mcp_token.rotate",
        "mcp_token.rotate",
        "mcp_token.revoke",
        "mcp_token.rotate",
    ]
    for row in rows:
        assert row.actor == "student"
        assert row.target_id == MCP_OWNER_SCOPE
        assert row.details["scope"] == MCP_OWNER_SCOPE
        assert row.details["all_scopes"] is True
        assert row.details["source"] == "web"
        serialized = str(row.details)
        for secret in (first_secret, second_secret, third_secret):
            assert secret not in serialized
            assert Security.token_hash(secret) not in serialized


async def test_owner_token_covers_every_path_scope_and_path_scope_stays_effective(
    app,
    database: Database,
) -> None:
    owner_token = await issue_token(database, MCP_OWNER_SCOPE)
    assert owner_token.startswith(INTERNAL_TOKEN_PREFIX)

    for scope in MCP_SCOPES:
        response = await post_jsonrpc(app, f"/mcp/{scope}", token=owner_token)
        assert response.status_code == 200, (scope, response.text)

    # The path scope, not the shared token, is the effective tool scope.
    async with mcp_session(app, "euler", owner_token) as session:
        refused = await session.call_tool(
            "wiki_apply",
            {
                "course": "ada",
                "type": "concept",
                "title": "EULER cross-course write",
                "body": "Should not be written.",
            },
        )
    error = error_payload(refused)
    assert error["code"] == "mcp.forbidden_scope"
    assert error["details"] == {
        "scope": "euler",
        "action": "wiki_apply",
        "course": "ada",
    }

    async with mcp_session(app, "ada", owner_token) as session:
        created = await session.call_tool(
            "wiki_apply",
            {
                "course": "ada",
                "type": "concept",
                "title": "ADA own-course write",
                "body": "Written through the ADA path scope.",
            },
        )
    assert created.is_error is False

    # The public friend endpoint still rejects the internal token.
    public = await post_jsonrpc(app, "/mcp", token=owner_token)
    assert public.status_code == 401
    assert public.json()["error"]["code"] == "mcp.unauthorized"


async def test_cli_default_rotate_status_and_revoke_cover_all_scopes(
    settings,
    database: Database,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    code = await _rotate_tokens(settings, "all", None, as_json=False)
    assert code == 0
    output = capsys.readouterr().out.strip()
    assert output.startswith(f"{INTERNAL_TOKEN_ENV}=")
    first_secret = output.split("=", 1)[1]
    assert first_secret.startswith(INTERNAL_TOKEN_PREFIX)

    status_code = await _print_token_status(settings, as_json=True)
    assert status_code == 0
    status_raw = capsys.readouterr().out
    status_body = json.loads(status_raw)
    assert status_body["scope"] == "all"
    assert status_body["configured"] is True
    assert status_body["status"] == "active"
    assert status_body["scopes"] == list(MCP_SCOPES)
    assert status_body["env_var"] == INTERNAL_TOKEN_ENV
    assert first_secret not in status_raw

    async with database.session() as session:
        assert await resolve_token_scope(session, first_secret) == MCP_OWNER_SCOPE

    revoke_code = await _revoke_token(settings, "all", as_json=True)
    assert revoke_code == 0
    revoke_body = json.loads(capsys.readouterr().out)
    assert revoke_body["status"] == "revoked"
    assert revoke_body["revoked_at"] is not None

    async with database.session() as session:
        assert await resolve_token_scope(session, first_secret) is None

    # Rotating again through the helper issues a fresh token.
    assert await _rotate_tokens(settings, "all", None, as_json=True) == 0
    body = json.loads(capsys.readouterr().out)
    assert body["scope"] == "all"
    assert body["status"] == "active"
    assert body["secret"].startswith(INTERNAL_TOKEN_PREFIX)
    assert body["secret"] != first_secret

    async with database.session() as session:
        assert await resolve_token_scope(session, body["secret"]) == MCP_OWNER_SCOPE
        rows = list(
            await session.scalars(
                select(AuditLog).where(AuditLog.target_type == "mcp_token").order_by(AuditLog.id)
            )
        )
    assert [row.action for row in rows] == [
        "mcp_token.rotate",
        "mcp_token.revoke",
        "mcp_token.rotate",
    ]
    assert all(row.details["source"] == "cli" for row in rows)
    assert all(row.actor == settings.admin_username for row in rows)


def test_cli_exposes_internal_mcp_token_commands(capsys: pytest.CaptureFixture[str]) -> None:
    for command in ("mcp-token-rotate", "mcp-token-status", "mcp-token-revoke"):
        with pytest.raises(SystemExit) as exit_info:
            main([command, "--help"])
        assert exit_info.value.code == 0
        output = capsys.readouterr().out
        assert "mcp" in output.lower()


def test_main_dispatches_mcp_token_rotate_with_all_as_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: dict[str, object] = {}

    async def fake_rotate(settings, scope, token, *, as_json=False) -> int:
        calls.update(scope=scope, token=token, as_json=as_json)
        return 0

    monkeypatch.setattr("atlas.cli.get_settings", lambda: object())
    monkeypatch.setattr("atlas.cli._rotate_tokens", fake_rotate)

    with pytest.raises(SystemExit) as exit_info:
        main(["mcp-token-rotate", "--json"])
    assert exit_info.value.code == 0
    assert calls == {"scope": "all", "token": None, "as_json": True}


def test_main_dispatches_mcp_token_revoke_with_all_as_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: dict[str, object] = {}

    async def fake_revoke(settings, scope, *, as_json=False) -> int:
        calls.update(scope=scope, as_json=as_json)
        return 0

    monkeypatch.setattr("atlas.cli.get_settings", lambda: object())
    monkeypatch.setattr("atlas.cli._revoke_token", fake_revoke)

    with pytest.raises(SystemExit) as exit_info:
        main(["mcp-token-revoke", "--json"])
    assert exit_info.value.code == 0
    assert calls == {"scope": "all", "as_json": True}
