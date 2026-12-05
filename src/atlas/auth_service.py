"""Authentication domain logic."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from atlas.config import Settings
from atlas.errors import InvalidCredentialsError, RateLimitedError
from atlas.models import AuthSession, LoginAttempt, User
from atlas.security import Security


def _now() -> datetime:
    return datetime.now(UTC)


async def ensure_admin_user(
    db: AsyncSession, security: Security, settings: Settings
) -> User | None:
    """Create the single local account if it does not exist yet.

    Re-running is safe; an existing account is never overwritten by the
    bootstrap secret.
    """
    if settings.admin_password is None:
        return None

    existing = await db.scalar(select(User).limit(1))
    if existing is not None:
        return existing

    user = User(
        username=settings.admin_username,
        password_hash=security.hash_password(settings.admin_password.get_secret_value()),
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return await db.scalar(select(User).limit(1))
    await db.refresh(user)
    return user


async def create_user(db: AsyncSession, security: Security, username: str, password: str) -> User:
    user = User(username=username, password_hash=security.hash_password(password))
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def set_user_password(
    db: AsyncSession, security: Security, username: str, password: str
) -> User:
    user = await db.scalar(select(User).where(User.username == username))
    if user is None:
        raise ValueError(f"unknown user: {username}")
    user.password_hash = security.hash_password(password)
    # A password change signs out every existing browser session.
    await db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    await db.commit()
    await db.refresh(user)
    return user


async def check_login_rate_limit(
    db: AsyncSession, settings: Settings, username: str, ip_address: str
) -> int | None:
    """Return Retry-After seconds when the username/IP pair is limited."""
    cutoff = _now() - timedelta(minutes=settings.login_window_minutes)
    await db.execute(
        delete(LoginAttempt).where(LoginAttempt.created_at < _now() - timedelta(days=1))
    )
    count, oldest = (
        await db.execute(
            select(func.count(LoginAttempt.id), func.min(LoginAttempt.created_at)).where(
                LoginAttempt.username == username,
                LoginAttempt.ip_address == ip_address,
                LoginAttempt.succeeded.is_(False),
                LoginAttempt.created_at >= cutoff,
            )
        )
    ).one()
    if count < settings.login_max_attempts:
        return None
    if oldest is None:
        return settings.login_window_minutes * 60
    retry_at = oldest + timedelta(minutes=settings.login_window_minutes)
    return max(1, int((retry_at - _now()).total_seconds()) + 1)


async def record_login_attempt(
    db: AsyncSession, username: str, ip_address: str, *, succeeded: bool
) -> None:
    db.add(
        LoginAttempt(
            username=username,
            ip_address=ip_address,
            succeeded=succeeded,
        )
    )
    await db.commit()


async def create_session(db: AsyncSession, settings: Settings, user: User) -> tuple[str, str]:
    session_token = Security.new_token()
    csrf_token = Security.new_token()
    db.add(
        AuthSession(
            token_hash=Security.token_hash(session_token),
            user_id=user.id,
            csrf_hash=Security.token_hash(csrf_token),
            expires_at=_now() + timedelta(hours=settings.session_ttl_hours),
        )
    )
    await db.commit()
    return session_token, csrf_token


async def get_active_session(db: AsyncSession, session_token: str) -> AuthSession | None:
    return await db.scalar(
        select(AuthSession)
        .options(selectinload(AuthSession.user))
        .where(
            AuthSession.token_hash == Security.token_hash(session_token),
            AuthSession.expires_at > _now(),
        )
    )


async def revoke_session(db: AsyncSession, session: AuthSession) -> None:
    await db.delete(session)
    await db.commit()


async def rotate_csrf_token(db: AsyncSession, session: AuthSession, csrf_token: str) -> None:
    session.csrf_hash = Security.token_hash(csrf_token)
    session.last_seen_at = _now()
    await db.commit()


async def authenticate(
    db: AsyncSession,
    security: Security,
    settings: Settings,
    *,
    username: str,
    password: str,
    ip_address: str,
) -> tuple[User, str, str]:
    retry_after = await check_login_rate_limit(db, settings, username, ip_address)
    if retry_after is not None:
        raise RateLimitedError(retry_after)

    user = await db.scalar(select(User).where(User.username == username))
    if user is None:
        security.verify_dummy_password(password)
        await record_login_attempt(db, username, ip_address, succeeded=False)
        raise InvalidCredentialsError()

    if not security.verify_password(user.password_hash, password):
        await record_login_attempt(db, username, ip_address, succeeded=False)
        raise InvalidCredentialsError()

    await record_login_attempt(db, username, ip_address, succeeded=True)
    session_token, csrf_token = await create_session(db, settings, user)
    return user, session_token, csrf_token
