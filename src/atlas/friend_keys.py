"""Friend API key lifecycle and bearer-token resolution.

Friend keys are a separate credential type from the internal per-scope MCP
tokens. The secret is a high-entropy opaque value with a recognizable prefix,
shown once at creation and stored only as its SHA-256 hash.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.errors import ApiError
from atlas.models import (
    AuditLog,
    FriendApiKey,
    OAuthAccessToken,
    OAuthAuthorizationCode,
    OAuthGrant,
    OAuthRefreshToken,
    utcnow,
)
from atlas.scopes import COURSE_CODES
from atlas.security import Security

FRIEND_KEY_PREFIX = "atlas_fk_"
FRIEND_KEY_MASKED = f"{FRIEND_KEY_PREFIX}••••••••"
MAX_LABEL_LENGTH = 120
MAX_NOTE_LENGTH = 500

_UNSET = object()


def generate_secret() -> str:
    """Return a fresh opaque bearer secret with 256 bits of entropy."""

    return f"{FRIEND_KEY_PREFIX}{secrets.token_urlsafe(32)}"


def _invalid_label() -> ApiError:
    return ApiError(
        "friend_key.invalid_label",
        "The key label must be between 1 and 120 characters.",
        status_code=422,
        details={"max_length": MAX_LABEL_LENGTH},
    )


def _invalid_courses() -> ApiError:
    return ApiError(
        "friend_key.invalid_courses",
        "Choose at least one valid course scope.",
        status_code=422,
        details={"allowed": list(COURSE_CODES)},
    )


def _invalid_note() -> ApiError:
    return ApiError(
        "friend_key.invalid_note",
        f"The key note must be at most {MAX_NOTE_LENGTH} characters.",
        status_code=422,
        details={"max_length": MAX_NOTE_LENGTH},
    )


def not_found_error(key_id: uuid.UUID | str) -> ApiError:
    return ApiError(
        "friend_key.not_found",
        "The requested friend API key was not found.",
        status_code=404,
        details={"key_id": str(key_id)},
    )


def normalize_label(value: object) -> str:
    if not isinstance(value, str):
        raise _invalid_label()
    label = value.strip()
    if not label or len(label) > MAX_LABEL_LENGTH:
        raise _invalid_label()
    return label


def normalize_note(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise _invalid_note()
    note = value.strip()
    if not note:
        return None
    if len(note) > MAX_NOTE_LENGTH:
        raise _invalid_note()
    return note


def normalize_course_scopes(value: object) -> list[str]:
    """Validate explicit course scopes and expand ``all`` to the six codes.

    The expansion happens at create/edit time and the six course codes are
    stored explicitly, so a course added later is not silently granted.
    """

    if not isinstance(value, (list, tuple)) or not value:
        raise _invalid_courses()
    expanded: set[str] = set()
    for raw in value:
        if not isinstance(raw, str):
            raise _invalid_courses()
        if raw == "all":
            expanded.update(COURSE_CODES)
        elif raw in COURSE_CODES:
            expanded.add(raw)
        else:
            raise _invalid_courses()
    if not expanded:
        raise _invalid_courses()
    return [course for course in COURSE_CODES if course in expanded]


def normalize_expiry(value: object) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, datetime):
        raise _invalid_expiry()
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _invalid_expiry() -> ApiError:
    return ApiError(
        "friend_key.invalid_expiry",
        "Provide a valid ISO 8601 expiry timestamp.",
        status_code=422,
    )


def parse_expiry_text(value: str) -> datetime:
    """Parse a CLI ISO 8601 timestamp (including ``Z``) into UTC."""

    text = value.strip()
    if text.endswith(("Z", "z")):
        text = f"{text[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise _invalid_expiry() from exc
    normalized = normalize_expiry(parsed)
    assert normalized is not None
    return normalized


def _iso(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def friend_key_status(row: FriendApiKey, *, now: datetime | None = None) -> str:
    if row.revoked_at is not None:
        return "revoked"
    moment = now or utcnow()
    if row.expires_at is not None and row.expires_at <= moment:
        return "expired"
    return "active"


def friend_key_dict(row: FriendApiKey, *, now: datetime | None = None) -> dict[str, Any]:
    """Return non-secret metadata for API responses, CLI output, and lists."""

    return {
        "id": str(row.id),
        "label": row.label,
        "note": row.note,
        "course_scopes": list(row.course_scopes or []),
        "expires_at": _iso(row.expires_at),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
        "last_used_at": _iso(row.last_used_at),
        "revoked_at": _iso(row.revoked_at),
        "status": friend_key_status(row, now=now),
        "secret_masked": FRIEND_KEY_MASKED,
    }


def _audit(
    session: AsyncSession,
    *,
    actor: str,
    action: str,
    key: FriendApiKey,
    details: dict[str, Any],
    source: str | None = None,
) -> None:
    payload = dict(details)
    if source:
        payload["source"] = source
    session.add(
        AuditLog(
            actor=actor[:64],
            action=action,
            target_type="friend_api_key",
            target_id=str(key.id),
            details=payload,
        )
    )


async def create_friend_key(
    session: AsyncSession,
    *,
    label: object,
    course_scopes: object,
    expires_at: object = None,
    note: object = None,
    actor: str,
    source: str | None = None,
) -> tuple[FriendApiKey, str]:
    normalized_label = normalize_label(label)
    normalized_scopes = normalize_course_scopes(course_scopes)
    normalized_expiry = normalize_expiry(expires_at)
    normalized_note = normalize_note(note)
    secret = generate_secret()
    row = FriendApiKey(
        label=normalized_label,
        note=normalized_note,
        course_scopes=normalized_scopes,
        token_hash=Security.token_hash(secret),
        expires_at=normalized_expiry,
    )
    session.add(row)
    await session.flush()
    _audit(
        session,
        actor=actor,
        action="friend_key.create",
        key=row,
        details={
            "label": row.label,
            "course_scopes": list(row.course_scopes),
            "expires_at": _iso(row.expires_at),
            "note": row.note,
        },
        source=source,
    )
    await session.commit()
    return row, secret


async def list_friend_keys(session: AsyncSession) -> list[FriendApiKey]:
    return list(
        await session.scalars(
            select(FriendApiKey).order_by(
                FriendApiKey.created_at.desc(),
                FriendApiKey.id.desc(),
            )
        )
    )


async def get_friend_key(session: AsyncSession, key_id: uuid.UUID | str) -> FriendApiKey:
    if isinstance(key_id, str):
        try:
            parsed = uuid.UUID(key_id)
        except ValueError as exc:
            raise not_found_error(key_id) from exc
    else:
        parsed = key_id
    row = await session.get(FriendApiKey, parsed)
    if row is None:
        raise not_found_error(parsed)
    return row


async def invalidate_expired_key_sessions(
    session: AsyncSession, key_id: uuid.UUID, *, now: datetime | None = None
) -> None:
    """Permanently end a key's OAuth connections when the key expires.

    Expiry behaves like revocation: grants are marked revoked and outstanding
    access/refresh tokens and authorization codes are expired. Extending the key
    later therefore never revives these credentials.
    """

    moment = now or utcnow()
    grant_ids = select(OAuthGrant.id).where(OAuthGrant.friend_key_id == key_id)
    await session.execute(
        update(OAuthGrant)
        .where(OAuthGrant.friend_key_id == key_id, OAuthGrant.revoked_at.is_(None))
        .values(revoked_at=moment)
    )
    await session.execute(
        update(OAuthAccessToken)
        .where(OAuthAccessToken.grant_id.in_(grant_ids), OAuthAccessToken.expires_at > moment)
        .values(expires_at=moment)
    )
    await session.execute(
        update(OAuthRefreshToken)
        .where(OAuthRefreshToken.grant_id.in_(grant_ids), OAuthRefreshToken.expires_at > moment)
        .values(expires_at=moment)
    )
    await session.execute(
        update(OAuthAuthorizationCode)
        .where(
            OAuthAuthorizationCode.friend_key_id == key_id,
            OAuthAuthorizationCode.expires_at > moment,
        )
        .values(expires_at=moment)
    )


async def update_friend_key(
    session: AsyncSession,
    key_id: uuid.UUID | str,
    *,
    label: object = _UNSET,
    course_scopes: object = _UNSET,
    expires_at: object = _UNSET,
    note: object = _UNSET,
    actor: str,
    source: str | None = None,
) -> FriendApiKey:
    row = await get_friend_key(session, key_id)
    if row.revoked_at is not None:
        raise ApiError(
            "friend_key.revoked",
            "A revoked friend API key cannot be edited.",
            status_code=409,
            details={"key_id": str(row.id)},
        )
    was_expired = friend_key_status(row) == "expired"

    changes: dict[str, dict[str, Any]] = {}
    if label is not _UNSET:
        normalized_label = normalize_label(label)
        if normalized_label != row.label:
            changes["label"] = {"from": row.label, "to": normalized_label}
            row.label = normalized_label
    if course_scopes is not _UNSET:
        normalized_scopes = normalize_course_scopes(course_scopes)
        if normalized_scopes != list(row.course_scopes or []):
            changes["course_scopes"] = {
                "from": list(row.course_scopes or []),
                "to": normalized_scopes,
            }
            row.course_scopes = normalized_scopes
    if expires_at is not _UNSET:
        normalized_expiry = normalize_expiry(expires_at)
        if normalized_expiry != row.expires_at:
            changes["expires_at"] = {
                "from": _iso(row.expires_at),
                "to": _iso(normalized_expiry),
            }
            row.expires_at = normalized_expiry
    if note is not _UNSET:
        normalized_note = normalize_note(note)
        if normalized_note != row.note:
            changes["note"] = {"from": row.note, "to": normalized_note}
            row.note = normalized_note

    if not changes:
        return row

    if was_expired or friend_key_status(row) == "expired":
        await invalidate_expired_key_sessions(session, row.id)
    row.updated_at = utcnow()
    _audit(
        session,
        actor=actor,
        action="friend_key.update",
        key=row,
        details={
            "label": row.label,
            "course_scopes": list(row.course_scopes or []),
            "expires_at": _iso(row.expires_at),
            "changed_fields": sorted(changes),
            "changes": changes,
        },
        source=source,
    )
    await session.commit()
    return row


async def revoke_friend_key(
    session: AsyncSession,
    key_id: uuid.UUID | str,
    *,
    actor: str,
    source: str | None = None,
) -> FriendApiKey:
    row = await get_friend_key(session, key_id)
    if row.revoked_at is not None:
        return row
    moment = utcnow()
    row.revoked_at = moment
    row.updated_at = moment
    _audit(
        session,
        actor=actor,
        action="friend_key.revoke",
        key=row,
        details={
            "label": row.label,
            "course_scopes": list(row.course_scopes or []),
            "revoked_at": _iso(moment),
        },
        source=source,
    )
    await session.commit()
    return row


async def resolve_friend_key(
    session: AsyncSession,
    secret: str,
    *,
    touch: bool = True,
    now: datetime | None = None,
) -> FriendApiKey | None:
    """Resolve an active friend key secret, optionally recording last use.

    Invalid, revoked, and expired secrets all return ``None`` without revealing
    which condition failed. Lookup is by SHA-256 hash and the stored digest is
    confirmed with a constant-time comparison.
    """

    if not secret or not secret.startswith(FRIEND_KEY_PREFIX):
        return None
    digest = Security.token_hash(secret)
    row = await session.scalar(select(FriendApiKey).where(FriendApiKey.token_hash == digest))
    if row is None:
        return None
    if not Security.tokens_equal(row.token_hash, digest):
        return None
    moment = now or utcnow()
    status = friend_key_status(row, now=moment)
    if status != "active":
        if status == "expired":
            await invalidate_expired_key_sessions(session, row.id, now=moment)
            await session.commit()
        return None
    if touch:
        row.last_used_at = moment
        await session.commit()
    return row
