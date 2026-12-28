"""OAuth 2.1 authorization-code grant in front of friend API keys.

Every secret (client secret, code, access token) is stored only as a SHA-256
hash. An access token never grants more than its connection's course snapshot
intersected with the key's current courses.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import exists, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.errors import ApiError
from atlas.friend_keys import (
    friend_key_status,
    get_friend_key,
    invalidate_expired_key_sessions,
)
from atlas.models import (
    AuditLog,
    FriendApiKey,
    OAuthAccessToken,
    OAuthAuthorizationCode,
    OAuthClient,
    OAuthGrant,
    OAuthRefreshToken,
    utcnow,
)
from atlas.oauth_clients import ClientMetadata, OAuthError, check_redirect_uri
from atlas.security import Security

ACCESS_TOKEN_PREFIX = "atlas_at_"
REFRESH_TOKEN_PREFIX = "atlas_rt_"


@dataclass(frozen=True)
class Connection:
    """What a valid access token is allowed to do right now."""

    key_id: str
    label: str
    courses: tuple[str, ...]
    client_id: str


@dataclass(frozen=True)
class Tokens:
    access_token: str
    refresh_token: str
    courses: list[str]


class SlidingWindowLimiter:
    """In-process limiter; the study service runs as a single process."""

    def __init__(self) -> None:
        self._hits: defaultdict[str, deque[float]] = defaultdict(deque)

    def retry_after(self, bucket: str, *, limit: int, window_seconds: int) -> int:
        """Record a hit, or return the seconds to wait if the bucket is full."""
        now = time.monotonic()
        hits = self._hits[bucket]
        while hits and hits[0] <= now - window_seconds:
            hits.popleft()
        if len(hits) >= limit:
            return int(hits[0] + window_seconds - now) + 1
        hits.append(now)
        return 0

    def reset(self) -> None:
        self._hits.clear()


def audit(
    session: AsyncSession, action: str, *, actor: str, target: str, **details: object
) -> None:
    session.add(
        AuditLog(
            actor=actor[:64],
            action=action,
            target_type="oauth",
            target_id=target[:200],
            details=details,
        )
    )


async def create_client(
    session: AsyncSession,
    *,
    name: str,
    redirect_uris: list[str],
    confidential: bool = False,
    actor: str,
) -> tuple[OAuthClient, str | None]:
    if not name.strip() or len(name.strip()) > 120 or not redirect_uris:
        raise OAuthError("invalid_client_metadata", "A name and a redirect URI are required.")
    secret = f"atlas_cs_{secrets.token_urlsafe(32)}" if confidential else None
    row = OAuthClient(
        client_id=f"atlas_client_{secrets.token_urlsafe(16)}",
        name=name.strip(),
        redirect_uris=[check_redirect_uri(uri) for uri in redirect_uris],
        secret_hash=Security.token_hash(secret) if secret else None,
    )
    session.add(row)
    audit(
        session,
        "oauth.client_create",
        actor=actor,
        target=row.client_id,
        client_name=row.name,
        confidential=confidential,
    )
    await session.commit()
    return row, secret


async def register_client(
    session: AsyncSession, metadata: ClientMetadata
) -> tuple[OAuthClient, str | None]:
    """Store a dynamically registered client, returning any secret once."""
    secret = f"atlas_cs_{secrets.token_urlsafe(32)}" if metadata.auth_method != "none" else None
    row = OAuthClient(
        client_id=f"atlas_client_{secrets.token_urlsafe(16)}",
        name=metadata.name,
        redirect_uris=metadata.redirect_uris,
        secret_hash=Security.token_hash(secret) if secret else None,
        registration="dcr",
    )
    session.add(row)
    audit(
        session,
        "oauth.client_register",
        actor="oauth",
        target=row.client_id,
        client_name=row.name,
        confidential=secret is not None,
    )
    await session.commit()
    return row, secret


async def _store_metadata_client(session: AsyncSession, client: OAuthClient) -> OAuthClient:
    """Persist a metadata-document client once a friend has approved it."""
    values = {"name": client.name, "redirect_uris": client.redirect_uris}
    await session.execute(
        insert(OAuthClient)
        .values(id=uuid.uuid4(), client_id=client.client_id, registration="cimd", **values)
        .on_conflict_do_update(index_elements=[OAuthClient.client_id], set_=values)
    )
    stored = await find_client(session, client.client_id)
    assert stored is not None
    return stored


async def find_client(session: AsyncSession, client_id: str) -> OAuthClient | None:
    return await session.scalar(select(OAuthClient).where(OAuthClient.client_id == client_id))


async def issue_code(
    session: AsyncSession,
    *,
    client: OAuthClient,
    key: FriendApiKey,
    courses: list[str],
    redirect_uri: str,
    resource: str,
    code_challenge: str,
    ttl_seconds: int,
) -> str:
    if client.registration == "cimd":
        client = await _store_metadata_client(session, client)
    code = f"atlas_ac_{secrets.token_urlsafe(32)}"
    session.add(
        OAuthAuthorizationCode(
            code_hash=Security.token_hash(code),
            client_id=client.id,
            friend_key_id=key.id,
            course_scopes=courses,
            redirect_uri=redirect_uri,
            resource=resource,
            code_challenge=code_challenge,
            expires_at=utcnow() + timedelta(seconds=ttl_seconds),
        )
    )
    audit(
        session,
        "oauth.authorize_granted",
        actor=f"friend:{key.label}",
        target=client.client_id,
        key_id=str(key.id),
        key_label=key.label,
        course_scopes=courses,
    )
    await session.commit()
    return code


def _s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


async def exchange_code(
    session: AsyncSession,
    *,
    client: OAuthClient,
    code: str,
    redirect_uri: str,
    verifier: str,
    resource: str | None,
    access_ttl_seconds: int,
    refresh_ttl_seconds: int,
) -> Tokens:
    invalid = OAuthError("invalid_grant", "The authorization code is not valid.")
    # The row lock serializes concurrent exchanges, so a code is used once.
    row = await session.scalar(
        select(OAuthAuthorizationCode)
        .where(OAuthAuthorizationCode.code_hash == Security.token_hash(code))
        .with_for_update()
    )
    if row is None or row.client_id != client.id:
        raise invalid
    if (
        row.redirect_uri != redirect_uri
        or not 43 <= len(verifier) <= 128
        or not verifier.isascii()
        or not Security.tokens_equal(_s256(verifier), row.code_challenge)
    ):
        raise invalid
    if resource is not None and resource != row.resource:
        raise OAuthError("invalid_target", "The resource does not match the authorization.")
    if row.used_at is not None:
        if row.grant_id is not None:
            await session.execute(
                update(OAuthGrant).where(OAuthGrant.id == row.grant_id).values(revoked_at=utcnow())
            )
        key = await session.get(FriendApiKey, row.friend_key_id)
        audit(
            session,
            "oauth.code_reuse",
            actor="oauth",
            target=client.client_id,
            oauth_client=client.client_id,
            key_label=key.label if key else None,
        )
        await session.commit()
        raise invalid
    key = await session.get(FriendApiKey, row.friend_key_id)
    key_status = friend_key_status(key) if key is not None else None
    if key is not None and key_status == "expired":
        await invalidate_expired_key_sessions(session, key.id)
        await session.commit()
        raise invalid
    if row.expires_at <= utcnow() or key is None or key_status != "active":
        raise invalid
    courses = [course for course in row.course_scopes if course in key.course_scopes]
    if not courses:
        raise invalid

    grant = OAuthGrant(
        id=uuid.uuid4(),
        client_id=client.id,
        friend_key_id=key.id,
        course_scopes=row.course_scopes,
        resource=row.resource,
    )
    session.add(grant)
    await session.flush()
    access_token, refresh_token = _add_tokens(
        session, grant.id, access_ttl_seconds, refresh_ttl_seconds
    )
    row.used_at = utcnow()
    row.grant_id = grant.id
    audit(
        session,
        "oauth.token_issued",
        actor=f"friend:{key.label}",
        target=client.client_id,
        key_id=str(key.id),
        key_label=key.label,
        oauth_client=client.client_id,
        connection_id=str(grant.id),
    )
    await session.commit()
    return Tokens(access_token, refresh_token, courses)


def _add_tokens(
    session: AsyncSession, grant_id: uuid.UUID, access_ttl: int, refresh_ttl: int
) -> tuple[str, str]:
    access = f"{ACCESS_TOKEN_PREFIX}{secrets.token_urlsafe(32)}"
    refresh = f"{REFRESH_TOKEN_PREFIX}{secrets.token_urlsafe(32)}"
    session.add(
        OAuthAccessToken(
            token_hash=Security.token_hash(access),
            grant_id=grant_id,
            expires_at=utcnow() + timedelta(seconds=access_ttl),
        )
    )
    session.add(
        OAuthRefreshToken(
            token_hash=Security.token_hash(refresh),
            grant_id=grant_id,
            expires_at=utcnow() + timedelta(seconds=refresh_ttl),
        )
    )
    return access, refresh


async def refresh_tokens(
    session: AsyncSession,
    *,
    client: OAuthClient,
    refresh_token: str,
    resource: str | None,
    scope: str | None,
    access_ttl_seconds: int,
    refresh_ttl_seconds: int,
) -> Tokens:
    """Rotate a refresh token. Presenting a used one revokes its connection."""
    invalid = OAuthError("invalid_grant", "The refresh token is not valid.")
    # The row lock serializes concurrent refreshes: the second one sees a used token.
    row = await session.scalar(
        select(OAuthRefreshToken)
        .where(OAuthRefreshToken.token_hash == Security.token_hash(refresh_token))
        .with_for_update()
    )
    grant = await session.get(OAuthGrant, row.grant_id) if row else None
    if row is None or grant is None or grant.client_id != client.id:
        raise invalid
    key = await session.get(FriendApiKey, grant.friend_key_id)
    if key is None:
        raise invalid
    details = {
        "key_id": str(key.id),
        "key_label": key.label,
        "oauth_client": client.client_id,
        "connection_id": str(grant.id),
    }
    if row.used_at is not None:
        grant.revoked_at = grant.revoked_at or utcnow()
        audit(session, "oauth.refresh_reuse", actor="oauth", target=client.client_id, **details)
        await session.commit()
        raise invalid
    key_status = friend_key_status(key)
    if key_status == "expired":
        await invalidate_expired_key_sessions(session, key.id)
        await session.commit()
        raise invalid
    if grant.revoked_at or row.expires_at <= utcnow() or key_status != "active":
        raise invalid
    if resource is not None and resource != grant.resource:
        raise OAuthError("invalid_target", "The resource does not match the authorization.")
    courses = [course for course in grant.course_scopes if course in key.course_scopes]
    if not courses:
        raise invalid
    if scope and not set(scope.split()) <= set(courses):
        raise OAuthError("invalid_scope", "The scope exceeds what was authorized.")
    row.used_at = grant.last_used_at = utcnow()
    access, refresh = _add_tokens(session, grant.id, access_ttl_seconds, refresh_ttl_seconds)
    audit(
        session,
        "oauth.token_refreshed",
        actor=f"friend:{key.label}",
        target=client.client_id,
        **details,
    )
    await session.commit()
    return Tokens(access, refresh, courses)


async def resolve_access_token(
    session: AsyncSession, token: str, *, resource: str
) -> Connection | None:
    found = (
        await session.execute(
            select(OAuthGrant, FriendApiKey, OAuthClient)
            .join(OAuthAccessToken, OAuthAccessToken.grant_id == OAuthGrant.id)
            .join(FriendApiKey, FriendApiKey.id == OAuthGrant.friend_key_id)
            .join(OAuthClient, OAuthClient.id == OAuthGrant.client_id)
            .where(
                OAuthAccessToken.token_hash == Security.token_hash(token),
                OAuthAccessToken.expires_at > utcnow(),
                OAuthGrant.revoked_at.is_(None),
                OAuthGrant.resource == resource,
            )
        )
    ).first()
    if found is None:
        return None
    grant, key, client = found
    key_status = friend_key_status(key)
    if key_status == "expired":
        await invalidate_expired_key_sessions(session, key.id)
        await session.commit()
        return None
    courses = tuple(course for course in grant.course_scopes if course in key.course_scopes)
    if key_status != "active" or not courses:
        return None
    grant.last_used_at = key.last_used_at = utcnow()
    await session.commit()
    return Connection(str(key.id), key.label, courses, client.client_id)


def _connection_not_found(connection_id: object) -> ApiError:
    return ApiError(
        "oauth_connection.not_found",
        "The requested OAuth connection was not found.",
        status_code=404,
        details={"connection_id": str(connection_id)},
    )


async def _has_live_token(session: AsyncSession, grant_id: uuid.UUID) -> bool:
    now = utcnow()
    live_refresh = select(OAuthRefreshToken.grant_id).where(
        OAuthRefreshToken.grant_id == grant_id,
        OAuthRefreshToken.used_at.is_(None),
        OAuthRefreshToken.expires_at > now,
    )
    live_access = select(OAuthAccessToken.grant_id).where(
        OAuthAccessToken.grant_id == grant_id, OAuthAccessToken.expires_at > now
    )
    return bool(await session.scalar(select(exists(live_refresh) | exists(live_access))))


async def _connection_dict(
    session: AsyncSession, grant: OAuthGrant, key: FriendApiKey, client: OAuthClient
) -> dict[str, Any]:
    courses = [course for course in grant.course_scopes if course in key.course_scopes]
    key_status = friend_key_status(key)
    if grant.revoked_at is not None:
        status = "revoked"
    elif key_status != "active":
        status = f"key_{key_status}"
    elif not await _has_live_token(session, grant.id):
        status = "expired"
    else:
        status = "active" if courses else "no_courses"
    return {
        "id": str(grant.id),
        "client_id": client.client_id,
        "client_name": client.name,
        "course_scopes": list(grant.course_scopes),
        "effective_course_scopes": courses,
        "created_at": grant.created_at.isoformat(),
        "last_used_at": grant.last_used_at.isoformat() if grant.last_used_at else None,
        "status": status,
    }


async def list_connections(session: AsyncSession, key_id: uuid.UUID | str) -> list[dict[str, Any]]:
    key = await get_friend_key(session, key_id)
    rows = await session.execute(
        select(OAuthGrant, OAuthClient)
        .join(OAuthClient, OAuthClient.id == OAuthGrant.client_id)
        .where(OAuthGrant.friend_key_id == key.id)
        .order_by(OAuthGrant.created_at.desc(), OAuthGrant.id)
    )
    return [await _connection_dict(session, grant, key, client) for grant, client in rows.all()]


async def revoke_connection(
    session: AsyncSession,
    key_id: uuid.UUID | str,
    connection_id: uuid.UUID | str,
    *,
    actor: str,
    source: str | None = None,
) -> dict[str, Any]:
    key = await get_friend_key(session, key_id)
    try:
        grant = await session.get(OAuthGrant, uuid.UUID(str(connection_id)))
    except ValueError as exc:
        raise _connection_not_found(connection_id) from exc
    if grant is None or grant.friend_key_id != key.id:
        raise _connection_not_found(connection_id)
    client = await session.get(OAuthClient, grant.client_id)
    assert client is not None  # grants cascade with their client
    if grant.revoked_at is None:
        grant.revoked_at = utcnow()
        audit(
            session,
            "oauth.connection_revoke",
            actor=actor,
            target=str(grant.id),
            key_id=str(key.id),
            key_label=key.label,
            oauth_client=client.client_id,
            source=source,
        )
        await session.commit()
    return await _connection_dict(session, grant, key, client)
