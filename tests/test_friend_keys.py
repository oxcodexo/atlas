from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select

from atlas.db import Database
from atlas.friend_keys import FRIEND_KEY_PREFIX, resolve_friend_key
from atlas.models import AuditLog, FriendApiKey, McpToken, User
from atlas.security import Security
from tests.conftest import TEST_PASSWORD
from tests.test_sources import authenticate


def future_expiry(days: int = 30) -> str:
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


async def create_key(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    *,
    label: str = "Friend key",
    course_scopes: list[str] | None = None,
    expires_at: str | None = None,
    note: str | None = None,
) -> httpx.Response:
    body: dict[str, object] = {
        "label": label,
        "course_scopes": ["ada"] if course_scopes is None else course_scopes,
    }
    if expires_at is not None:
        body["expires_at"] = expires_at
    if note is not None:
        body["note"] = note
    return await client.post("/api/friend-keys", json=body, headers=headers)


async def test_friend_key_endpoints_require_a_session(client: httpx.AsyncClient) -> None:
    listing = await client.get("/api/friend-keys")
    assert listing.status_code == 401
    assert listing.json()["error"]["code"] == "auth.unauthenticated"

    created = await client.post(
        "/api/friend-keys",
        json={"label": "Friend", "course_scopes": ["ada"]},
    )
    assert created.status_code in (401, 403)

    missing = await client.patch("/api/friend-keys/not-a-key", json={"label": "x"})
    assert missing.status_code in (401, 403)

    revoked = await client.post("/api/friend-keys/not-a-key/revoke")
    assert revoked.status_code in (401, 403)


async def test_friend_key_mutations_require_csrf(client: httpx.AsyncClient, login) -> None:
    assert (await login(client)).status_code == 200
    headers = {"X-CSRF-Token": client.cookies.get("atlas_csrf")}

    no_csrf = await client.post(
        "/api/friend-keys",
        json={"label": "Friend", "course_scopes": ["ada"]},
    )
    assert no_csrf.status_code == 403
    assert no_csrf.json()["error"]["code"] == "auth.csrf_invalid"

    created = await create_key(client, headers)
    assert created.status_code == 201, created.text
    key_id = created.json()["id"]

    bad_csrf = await client.patch(
        f"/api/friend-keys/{key_id}",
        json={"label": "Renamed"},
        headers={"X-CSRF-Token": "tampered"},
    )
    assert bad_csrf.status_code == 403
    assert bad_csrf.json()["error"]["code"] == "auth.csrf_invalid"

    no_revoke_csrf = await client.post(f"/api/friend-keys/{key_id}/revoke")
    assert no_revoke_csrf.status_code == 403


async def test_non_owner_session_is_rejected(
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
    session = await client.get("/api/auth/session")
    assert session.status_code == 200
    assert session.json()["user"]["is_owner"] is False
    headers = {"X-CSRF-Token": client.cookies.get("atlas_csrf")}

    listing = await client.get("/api/friend-keys")
    assert listing.status_code == 403
    assert listing.json()["error"]["code"] == "auth.owner_required"

    created = await create_key(client, headers)
    assert created.status_code == 403
    assert created.json()["error"]["code"] == "auth.owner_required"


async def test_create_key_returns_secret_once_and_stores_only_its_hash(
    client: httpx.AsyncClient,
    database: Database,
    login,
) -> None:
    headers = await authenticate(client, login)

    response = await create_key(
        client,
        headers,
        label="Alice laptop",
        course_scopes=["euler", "ada"],
        expires_at=future_expiry(),
        note="Study group laptop",
    )
    assert response.status_code == 201, response.text
    body = response.json()
    secret = body["secret"]
    assert secret.startswith("atlas_fk_")
    assert len(secret) >= 40
    assert body["label"] == "Alice laptop"
    assert body["note"] == "Study group laptop"
    assert body["course_scopes"] == ["ada", "euler"]
    assert body["status"] == "active"
    assert body["revoked_at"] is None
    assert body["last_used_at"] is None
    assert body["expires_at"] is not None
    assert body["created_at"] and body["updated_at"]
    assert body["secret_masked"].startswith("atlas_fk_")
    assert secret not in body["secret_masked"]

    # Listing and detail never reveal the secret again.
    listing = await client.get("/api/friend-keys")
    assert listing.status_code == 200
    assert secret not in listing.text
    assert listing.json()["items"][0]["id"] == body["id"]
    assert listing.json()["items"][0]["secret_masked"] == body["secret_masked"]

    detail = await client.get(f"/api/friend-keys/{body['id']}")
    assert detail.status_code == 200
    assert secret not in detail.text

    # The database stores only the SHA-256 hash; never the plaintext.
    async with database.session() as session:
        rows = list(await session.scalars(select(FriendApiKey)))
        audit_rows = list(await session.scalars(select(AuditLog)))
    assert len(rows) == 1
    row = rows[0]
    assert row.token_hash == Security.token_hash(secret)
    assert row.token_hash == hashlib.sha256(secret.encode("utf-8")).hexdigest()
    assert secret not in str(row.__dict__)
    assert secret not in str(listing.json())
    assert secret not in str(detail.json())
    assert all(secret not in str(audit.details) for audit in audit_rows)
    assert all(secret not in str(audit.action) for audit in audit_rows)


async def test_create_key_validates_label_and_courses(client: httpx.AsyncClient, login) -> None:
    headers = await authenticate(client, login)

    blank_label = await create_key(client, headers, label="   ")
    assert blank_label.status_code == 422
    assert blank_label.json()["error"]["code"] == "friend_key.invalid_label"

    no_courses = await create_key(client, headers, course_scopes=[])
    assert no_courses.status_code == 422
    assert no_courses.json()["error"]["code"] == "friend_key.invalid_courses"

    invalid = await create_key(client, headers, course_scopes=["ada", "biology"])
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "friend_key.invalid_courses"

    # Owner-only scopes are never valid friend-key scopes.
    owner_scope = await create_key(client, headers, course_scopes=["atlas"])
    assert owner_scope.status_code == 422

    bad_expiry = await client.post(
        "/api/friend-keys",
        json={"label": "Bad date", "course_scopes": ["ada"], "expires_at": "tomorrow"},
        headers=headers,
    )
    assert bad_expiry.status_code == 422


async def test_all_courses_expands_to_the_six_explicit_courses(
    client: httpx.AsyncClient, login
) -> None:
    headers = await authenticate(client, login)

    response = await create_key(client, headers, course_scopes=["all"])
    assert response.status_code == 201, response.text
    assert response.json()["course_scopes"] == [
        "ada",
        "euler",
        "turing",
        "codd",
        "shannon",
        "berners",
    ]


async def test_friend_keys_are_independent_of_owner_mcp_tokens(
    client: httpx.AsyncClient, database: Database, login
) -> None:
    async with database.session() as session:
        session.add(
            McpToken(
                scope="ada",
                token_hash=Security.token_hash("owner-token-long-enough-for-tests"),
            )
        )
        await session.commit()

    headers = await authenticate(client, login)
    created = await create_key(client, headers)
    assert created.status_code == 201, created.text
    secret = created.json()["secret"]

    async with database.session() as session:
        tokens = list(await session.scalars(select(McpToken)))
        keys = list(await session.scalars(select(FriendApiKey)))
    assert len(tokens) == 1
    assert tokens[0].scope == "ada"
    assert tokens[0].token_hash == Security.token_hash("owner-token-long-enough-for-tests")
    assert len(keys) == 1
    assert keys[0].token_hash != tokens[0].token_hash
    assert secret not in tokens[0].token_hash


async def test_list_reports_masked_metadata_status_and_last_used(
    client: httpx.AsyncClient,
    database: Database,
    login,
) -> None:
    headers = await authenticate(client, login)

    active = (await create_key(client, headers, label="Active")).json()
    expired = (
        await create_key(
            client,
            headers,
            label="Expired",
            expires_at=(datetime.now(UTC) - timedelta(days=1)).isoformat(),
        )
    ).json()
    revoked = (await create_key(client, headers, label="Revoked")).json()
    revoke_response = await client.post(f"/api/friend-keys/{revoked['id']}/revoke", headers=headers)
    assert revoke_response.status_code == 200

    before = (await client.get("/api/friend-keys")).json()["items"]
    by_id = {item["id"]: item for item in before}
    assert by_id[active["id"]]["status"] == "active"
    assert by_id[expired["id"]]["status"] == "expired"
    assert by_id[revoked["id"]]["status"] == "revoked"
    assert by_id[revoked["id"]]["revoked_at"] is not None
    for item in before:
        assert item["secret_masked"] == f"{FRIEND_KEY_PREFIX}••••••••"
        assert "secret" not in item
        assert "token_hash" not in item
        assert item["last_used_at"] is None
        expected = {
            "id",
            "label",
            "note",
            "course_scopes",
            "expires_at",
            "created_at",
            "updated_at",
            "last_used_at",
            "revoked_at",
            "status",
            "secret_masked",
        }
        assert set(item) == expected | {"active_connections"}

    listing_text = (await client.get("/api/friend-keys")).text
    for item in (active, expired, revoked):
        assert item["secret"] not in listing_text

    # Resolving an active key records last use; rejected keys do not.
    async with database.session() as session:
        resolved = await resolve_friend_key(session, active["secret"])
        assert resolved is not None
        assert str(resolved.id) == active["id"]
        assert await resolve_friend_key(session, expired["secret"]) is None
        assert await resolve_friend_key(session, revoked["secret"]) is None
        assert await resolve_friend_key(session, "not-a-friend-key") is None
        wrong_secret = active["secret"][:-1] + ("A" if active["secret"][-1] != "A" else "B")
        assert await resolve_friend_key(session, wrong_secret) is None

    after = {item["id"]: item for item in (await client.get("/api/friend-keys")).json()["items"]}
    assert after[active["id"]]["last_used_at"] is not None
    assert after[expired["id"]]["last_used_at"] is None
    assert after[revoked["id"]]["last_used_at"] is None


async def test_update_key_edits_label_scopes_expiry_and_audits(
    client: httpx.AsyncClient,
    database: Database,
    login,
) -> None:
    headers = await authenticate(client, login)
    created = (
        await create_key(
            client,
            headers,
            label="Initial",
            course_scopes=["ada"],
            expires_at=future_expiry(),
            note="Initial note",
        )
    ).json()
    key_id = created["id"]
    secret = created["secret"]

    response = await client.patch(
        f"/api/friend-keys/{key_id}",
        json={
            "label": "Renamed",
            "course_scopes": ["shannon", "codd", "all"][:2],
            "expires_at": None,
            "note": "Updated note",
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == key_id
    assert body["label"] == "Renamed"
    assert body["course_scopes"] == ["codd", "shannon"]
    assert body["expires_at"] is None
    assert body["note"] == "Updated note"
    assert "secret" not in body
    assert secret not in response.text

    # Omitted fields stay unchanged.
    partial = await client.patch(
        f"/api/friend-keys/{key_id}",
        json={"label": "Only label"},
        headers=headers,
    )
    assert partial.status_code == 200
    assert partial.json()["label"] == "Only label"
    assert partial.json()["course_scopes"] == ["codd", "shannon"]
    assert partial.json()["note"] == "Updated note"

    # An explicit expiry can be added again.
    updated_expiry = future_expiry(10)
    extended = await client.patch(
        f"/api/friend-keys/{key_id}",
        json={"expires_at": updated_expiry},
        headers=headers,
    )
    assert extended.status_code == 200
    assert extended.json()["expires_at"] is not None

    invalid_courses = await client.patch(
        f"/api/friend-keys/{key_id}",
        json={"course_scopes": []},
        headers=headers,
    )
    assert invalid_courses.status_code == 422
    assert invalid_courses.json()["error"]["code"] == "friend_key.invalid_courses"

    blank_label = await client.patch(
        f"/api/friend-keys/{key_id}",
        json={"label": " "},
        headers=headers,
    )
    assert blank_label.status_code == 422
    assert blank_label.json()["error"]["code"] == "friend_key.invalid_label"

    unchanged = (await client.get(f"/api/friend-keys/{key_id}")).json()
    assert unchanged["label"] == "Only label"
    assert unchanged["course_scopes"] == ["codd", "shannon"]

    missing = await client.patch(
        "/api/friend-keys/00000000-0000-0000-0000-000000000000",
        json={"label": "Nope"},
        headers=headers,
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "friend_key.not_found"

    async with database.session() as session:
        rows = list(
            await session.scalars(
                select(AuditLog)
                .where(AuditLog.target_type == "friend_api_key")
                .order_by(AuditLog.id)
            )
        )
    assert [row.action for row in rows] == [
        "friend_key.create",
        "friend_key.update",
        "friend_key.update",
        "friend_key.update",
    ]
    assert {row.actor for row in rows} == {"student"}
    assert {row.target_id for row in rows} == {key_id}
    update_details = rows[1].details
    assert update_details["changed_fields"] == [
        "course_scopes",
        "expires_at",
        "label",
        "note",
    ]
    assert update_details["changes"]["course_scopes"] == {
        "from": ["ada"],
        "to": ["codd", "shannon"],
    }
    serialized = " ".join(str(row.details) for row in rows) + " ".join(
        str(row.action) for row in rows
    )
    assert secret not in serialized
    assert Security.token_hash(secret) not in serialized


async def test_revoke_key_is_immediate_audited_and_blocks_edits(
    client: httpx.AsyncClient,
    database: Database,
    login,
) -> None:
    headers = await authenticate(client, login)
    created = (await create_key(client, headers, label="Leaked key")).json()
    key_id = created["id"]
    secret = created["secret"]

    response = await client.post(f"/api/friend-keys/{key_id}/revoke", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "revoked"
    assert body["revoked_at"] is not None
    assert "secret" not in body
    assert secret not in response.text

    async with database.session() as session:
        assert await resolve_friend_key(session, secret) is None

    edit = await client.patch(
        f"/api/friend-keys/{key_id}",
        json={"label": "Should fail"},
        headers=headers,
    )
    assert edit.status_code == 409
    assert edit.json()["error"]["code"] == "friend_key.revoked"

    # Revoking an already revoked key is idempotent and stays revoked.
    again = await client.post(f"/api/friend-keys/{key_id}/revoke", headers=headers)
    assert again.status_code == 200
    assert again.json()["revoked_at"] == body["revoked_at"]

    async with database.session() as session:
        rows = list(
            await session.scalars(
                select(AuditLog)
                .where(AuditLog.target_type == "friend_api_key")
                .order_by(AuditLog.id)
            )
        )
    assert [row.action for row in rows] == ["friend_key.create", "friend_key.revoke"]
    assert all(secret not in str(row.details) for row in rows)
    assert all(Security.token_hash(secret) not in str(row.details) for row in rows)


async def test_expired_key_can_be_extended_and_status_tracks_expiry(
    client: httpx.AsyncClient,
    database: Database,
    login,
) -> None:
    headers = await authenticate(client, login)
    created = (
        await create_key(
            client,
            headers,
            label="Temporary",
            expires_at=(datetime.now(UTC) - timedelta(hours=1)).isoformat(),
        )
    ).json()
    assert created["status"] == "expired"
    key_id = created["id"]
    secret = created["secret"]

    async with database.session() as session:
        assert await resolve_friend_key(session, secret) is None

    extended = await client.patch(
        f"/api/friend-keys/{key_id}",
        json={"expires_at": future_expiry(2)},
        headers=headers,
    )
    assert extended.status_code == 200
    assert extended.json()["status"] == "active"

    async with database.session() as session:
        assert await resolve_friend_key(session, secret) is not None

    listed = (await client.get("/api/friend-keys")).json()["items"][0]
    assert listed["status"] == "active"
    assert listed["last_used_at"] is not None
