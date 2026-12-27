from __future__ import annotations

import httpx
from sqlalchemy import select

from atlas.db import Database
from atlas.models import AuditLog, User
from tests.conftest import TEST_PASSWORD


def _session_set_cookie(response: httpx.Response) -> str:
    for header in response.headers.get_list("set-cookie"):
        if header.startswith("atlas_session="):
            return header
    raise AssertionError("atlas_session cookie was not set")


async def test_csrf_token_is_issued_and_login_requires_it(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/auth/csrf")
    assert response.status_code == 200
    token = response.json()["csrf_token"]
    assert client.cookies.get("atlas_csrf") == token

    missing = await client.post(
        "/api/auth/login",
        json={"username": "student", "password": TEST_PASSWORD},
    )
    assert missing.status_code == 403
    assert missing.json()["error"]["code"] == "auth.csrf_invalid"

    mismatched = await client.post(
        "/api/auth/login",
        json={"username": "student", "password": TEST_PASSWORD},
        headers={"X-CSRF-Token": f"{token}-tampered"},
    )
    assert mismatched.status_code == 403
    assert client.cookies.get("atlas_session") is None


async def test_login_sets_httponly_samesite_cookie_and_opens_session(
    client: httpx.AsyncClient, login
) -> None:
    response = await login(client)
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["username"] == "student"
    assert body["user"]["is_owner"] is True
    assert body["csrf_token"]
    assert body["expires_at"]

    session_cookie = _session_set_cookie(response)
    lowered = session_cookie.lower()
    assert "httponly" in lowered
    assert "samesite=lax" in lowered
    assert "secure" not in lowered
    assert client.cookies.get("atlas_session")

    csrf_cookie = next(
        header
        for header in response.headers.get_list("set-cookie")
        if header.startswith("atlas_csrf=")
    )
    assert "httponly" not in csrf_cookie.lower()

    session = await client.get("/api/auth/session")
    assert session.status_code == 200
    assert session.json()["user"]["username"] == "student"
    assert session.json()["csrf_token"]


async def test_https_login_sets_secure_session_and_csrf_cookies(app) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="https://atlas-test.tailnet.ts.net",
    ) as secure_client:
        csrf_response = await secure_client.get("/api/auth/csrf")
        csrf_cookie = next(
            header
            for header in csrf_response.headers.get_list("set-cookie")
            if header.startswith("atlas_csrf=")
        )
        assert "secure" in csrf_cookie.lower()

        response = await secure_client.post(
            "/api/auth/login",
            json={"username": "student", "password": TEST_PASSWORD},
            headers={
                "X-CSRF-Token": csrf_response.json()["csrf_token"],
                "Origin": "https://atlas-test.tailnet.ts.net",
            },
        )
        assert response.status_code == 200
        assert "secure" in _session_set_cookie(response).lower()
        secure_csrf = next(
            header
            for header in response.headers.get_list("set-cookie")
            if header.startswith("atlas_csrf=")
        )
        assert "secure" in secure_csrf.lower()
        assert (await secure_client.get("/api/auth/session")).status_code == 200


async def test_state_changing_requests_require_csrf(client: httpx.AsyncClient, login) -> None:
    assert (await login(client)).status_code == 200
    csrf_token = client.cookies.get("atlas_csrf")

    missing = await client.post("/api/auth/logout")
    assert missing.status_code == 403
    assert (await client.get("/api/auth/session")).status_code == 200

    wrong = await client.post("/api/auth/logout", headers={"X-CSRF-Token": f"{csrf_token}-wrong"})
    assert wrong.status_code == 403
    assert (await client.get("/api/auth/session")).status_code == 200

    assert (
        await client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_token})
    ).status_code == 204


async def test_csrf_token_must_belong_to_the_session(client: httpx.AsyncClient, login) -> None:
    assert (await login(client)).status_code == 200
    unbound = "not-the-token-that-was-issued-with-this-session"
    client.cookies.set("atlas_csrf", unbound)
    response = await client.post("/api/auth/logout", headers={"X-CSRF-Token": unbound})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "auth.csrf_invalid"


async def test_logout_revokes_the_server_side_session(
    client: httpx.AsyncClient, app, login
) -> None:
    assert (await login(client)).status_code == 200
    old_session = client.cookies.get("atlas_session")
    csrf_token = client.cookies.get("atlas_csrf")
    assert old_session and csrf_token

    logout = await client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_token})
    assert logout.status_code == 204
    assert (await client.get("/api/auth/session")).status_code == 401

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as replayed:
        replayed.cookies.set("atlas_session", old_session)
        response = await replayed.get("/api/auth/session")
        assert response.status_code == 401


async def test_wrong_password_failures_are_rate_limited(client: httpx.AsyncClient, login) -> None:
    for _ in range(3):
        response = await login(client, password="not-the-password")
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "auth.invalid_credentials"

    blocked = await login(client)
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "auth.rate_limited"
    assert int(blocked.headers["retry-after"]) > 0


async def test_unknown_user_gets_the_same_public_error(client: httpx.AsyncClient, login) -> None:
    response = await login(client, username="nobody", password="whatever")
    assert response.status_code == 401
    assert response.json()["error"] == {
        "code": "auth.invalid_credentials",
        "message": "Incorrect username or password.",
        "details": {},
    }


async def test_login_rejects_a_foreign_origin(client: httpx.AsyncClient) -> None:
    token = (await client.get("/api/auth/csrf")).json()["csrf_token"]
    payload = {"username": "student", "password": TEST_PASSWORD}
    rejected = await client.post(
        "/api/auth/login",
        json=payload,
        headers={"X-CSRF-Token": token, "Origin": "http://evil.example"},
    )
    assert rejected.status_code == 403

    accepted = await client.post(
        "/api/auth/login",
        json=payload,
        headers={"X-CSRF-Token": token, "Origin": "http://testserver"},
    )
    assert accepted.status_code == 200


async def test_validation_errors_do_not_echo_submitted_credentials(
    client: httpx.AsyncClient,
) -> None:
    token = (await client.get("/api/auth/csrf")).json()["csrf_token"]
    sentinel = "do-not-echo-" + "x" * 1100
    response = await client.post(
        "/api/auth/login",
        json={"username": "student", "password": sentinel},
        headers={"X-CSRF-Token": token},
    )
    assert response.status_code == 422
    assert sentinel not in response.text


async def test_unauthenticated_requests_are_rejected(client: httpx.AsyncClient) -> None:
    session = await client.get("/api/auth/session")
    assert session.status_code == 401
    assert session.json()["error"]["code"] == "auth.unauthenticated"

    health = await client.get("/api/system/health")
    assert health.status_code == 401


async def test_password_is_hashed_with_argon2id(
    client: httpx.AsyncClient, database: Database, login
) -> None:
    assert (await login(client)).status_code == 200
    async with database.session() as session:
        password_hash = await session.scalar(select(User.password_hash))
    assert password_hash is not None
    assert password_hash.startswith("$argon2id$")
    assert TEST_PASSWORD not in password_hash


async def test_auth_events_are_audited_without_credentials(
    client: httpx.AsyncClient, database: Database, login
) -> None:
    token = (await client.get("/api/auth/csrf")).json()["csrf_token"]
    failed = await client.post(
        "/api/auth/login",
        json={"username": "student", "password": "wrong-password"},
        headers={"X-CSRF-Token": token},
    )
    assert failed.status_code == 401
    assert (await login(client)).status_code == 200
    logout = await client.post(
        "/api/auth/logout",
        headers={"X-CSRF-Token": client.cookies.get("atlas_csrf")},
    )
    assert logout.status_code == 204

    async with database.session() as session:
        rows = list(
            await session.scalars(
                select(AuditLog).where(AuditLog.target_type == "auth").order_by(AuditLog.id)
            )
        )

    assert [row.action for row in rows] == [
        "auth.login_failed",
        "auth.login",
        "auth.logout",
    ]
    assert {row.actor for row in rows} == {"student"}
    serialized = " ".join(str(row.details) for row in rows)
    assert TEST_PASSWORD not in serialized
    assert "wrong-password" not in serialized
    assert client.cookies.get("atlas_session") is None


async def test_system_audit_endpoint_lists_auth_events(
    client: httpx.AsyncClient, database: Database, login
) -> None:
    assert (await login(client)).status_code == 200
    headers = {"X-CSRF-Token": client.cookies.get("atlas_csrf")}

    response = await client.get(
        "/api/system/audit?action=auth.login",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert len(items) == 1
    assert items[0]["action"] == "auth.login"
    assert items[0]["actor"] == "student"
    assert items[0]["target_type"] == "auth"
