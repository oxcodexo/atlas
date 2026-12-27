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
from urllib.parse import urlsplit

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.friend_keys import friend_key_status
from atlas.models import (
    AuditLog,
    FriendApiKey,
    OAuthAccessToken,
    OAuthAuthorizationCode,
    OAuthClient,
    OAuthGrant,
    utcnow,
)
from atlas.security import Security

ACCESS_TOKEN_PREFIX = "atlas_at_"


class OAuthError(Exception):
    def __init__(self, error: str, description: str, status_code: int = 400) -> None:
        super().__init__(description)
        self.error = error
        self.description = description
        self.status_code = status_code


@dataclass(frozen=True)
class Connection:
    """What a valid access token is allowed to do right now."""

    key_id: str
    label: str
    courses: tuple[str, ...]
    client_id: str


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
            target_id=target,
            details=details,
        )
    )


def _check_redirect_uri(uri: str) -> str:
    parsed = urlsplit(uri)
    loopback = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if (
        parsed.fragment
        or not parsed.netloc
        or not (parsed.scheme == "https" or (parsed.scheme == "http" and loopback))
    ):
        raise OAuthError(
            "invalid_redirect_uri",
            f"Redirect URIs must be https (or loopback http) without a fragment: {uri}",
        )
    return uri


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
        redirect_uris=[_check_redirect_uri(uri) for uri in redirect_uris],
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
    ttl_seconds: int,
) -> tuple[str, list[str]]:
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
        audit(session, "oauth.code_reuse", actor="oauth", target=client.client_id)
        await session.commit()
        raise invalid
    key = await session.get(FriendApiKey, row.friend_key_id)
    if row.expires_at <= utcnow() or key is None or friend_key_status(key) != "active":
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
    token = f"{ACCESS_TOKEN_PREFIX}{secrets.token_urlsafe(32)}"
    session.add(
        OAuthAccessToken(
            token_hash=Security.token_hash(token),
            grant_id=grant.id,
            expires_at=utcnow() + timedelta(seconds=ttl_seconds),
        )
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
        connection_id=str(grant.id),
    )
    await session.commit()
    return token, courses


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
    courses = tuple(course for course in grant.course_scopes if course in key.course_scopes)
    if friend_key_status(key) != "active" or not courses:
        return None
    grant.last_used_at = key.last_used_at = utcnow()
    await session.commit()
    return Connection(str(key.id), key.label, courses, client.client_id)


async def revoke_grant(session: AsyncSession, grant_id: uuid.UUID, *, actor: str) -> None:
    grant = await session.get(OAuthGrant, grant_id)
    if grant is None or grant.revoked_at is not None:
        return
    grant.revoked_at = utcnow()
    audit(session, "oauth.connection_revoke", actor=actor, target=str(grant.id))
    await session.commit()
