from __future__ import annotations

import httpx
import pytest
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from atlas.db import Database
from atlas.models import User


async def _csrf(client: httpx.AsyncClient, login) -> str:
    response = await login(client)
    assert response.status_code == 200
    return response.json()["csrf_token"]


async def test_login_and_session_start_in_english(client: httpx.AsyncClient, login) -> None:
    response = await login(client)
    assert response.status_code == 200
    assert response.json()["user"]["language"] == "en"

    session = await client.get("/api/auth/session")
    assert session.status_code == 200
    assert session.json()["user"]["language"] == "en"


async def test_patch_me_requires_a_session_and_csrf(client: httpx.AsyncClient, login) -> None:
    csrf = await _csrf(client, login)

    missing_csrf = await client.patch("/api/auth/me", json={"language": "fr"})
    assert missing_csrf.status_code == 403
    assert missing_csrf.json()["error"]["code"] == "auth.csrf_invalid"

    changed = await client.patch(
        "/api/auth/me",
        json={"language": "fr"},
        headers={"X-CSRF-Token": csrf},
    )
    assert changed.status_code == 200
    assert changed.json()["language"] == "fr"


async def test_patch_me_requires_an_authenticated_session(client: httpx.AsyncClient) -> None:
    csrf = (await client.get("/api/auth/csrf")).json()["csrf_token"]
    response = await client.patch(
        "/api/auth/me",
        json={"language": "fr"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "auth.unauthenticated"


async def test_language_change_persists_across_sessions(client: httpx.AsyncClient, login) -> None:
    csrf = await _csrf(client, login)
    changed = await client.patch(
        "/api/auth/me",
        json={"language": "fr"},
        headers={"X-CSRF-Token": csrf},
    )
    assert changed.status_code == 200

    logout = await client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    assert logout.status_code == 204

    signed_in_again = await login(client)
    assert signed_in_again.status_code == 200
    assert signed_in_again.json()["user"]["language"] == "fr"

    session = await client.get("/api/auth/session")
    assert session.json()["user"]["language"] == "fr"


async def test_unsupported_language_is_rejected_with_the_error_contract(
    client: httpx.AsyncClient, login
) -> None:
    csrf = await _csrf(client, login)
    response = await client.patch(
        "/api/auth/me",
        json={"language": "de"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["message"] == "The request is invalid."
    assert "errors" in error["details"]


async def test_database_rejects_an_unsupported_language(
    client: httpx.AsyncClient, login, database: Database
) -> None:
    assert (await login(client)).status_code == 200
    async with database.session() as session:
        with pytest.raises(IntegrityError):
            await session.execute(update(User).values(language="de"))
            await session.commit()


async def test_public_errors_carry_a_code_and_an_english_fallback(
    client: httpx.AsyncClient,
) -> None:
    response = await client.get("/api/auth/session")
    assert response.status_code == 401
    assert response.json()["error"] == {
        "code": "auth.unauthenticated",
        "message": "You must sign in to continue.",
        "details": {},
    }
