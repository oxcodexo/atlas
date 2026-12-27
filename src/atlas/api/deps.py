"""FastAPI dependencies shared by the API routers."""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.auth_service import get_active_session
from atlas.config import Settings
from atlas.errors import ApiError, CsrfError, UnauthenticatedError
from atlas.models import AuthSession
from atlas.security import Security


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.db.session() as session:
        yield session


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_security(request: Request) -> Security:
    security: Security = request.app.state.security
    return security


async def get_current_session(
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthSession:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise UnauthenticatedError()
    session = await get_active_session(db, token)
    if session is None:
        raise UnauthenticatedError()
    return session


async def require_session_csrf(
    request: Request,
    session: AuthSession = Depends(get_current_session),
) -> AuthSession:
    header_token = request.headers.get("x-csrf-token", "")
    if not header_token or not Security.tokens_equal(
        Security.token_hash(header_token), session.csrf_hash
    ):
        raise CsrfError()
    return session


def _require_owner(session: AuthSession, settings: Settings) -> AuthSession:
    if session.user.username != settings.admin_username:
        raise ApiError(
            "auth.owner_required",
            "Only the owner account can perform this action.",
            status_code=403,
        )
    return session


async def get_owner_session(
    session: AuthSession = Depends(get_current_session),
    settings: Settings = Depends(get_settings),
) -> AuthSession:
    return _require_owner(session, settings)


async def require_owner_session_csrf(
    session: AuthSession = Depends(require_session_csrf),
    settings: Settings = Depends(get_settings),
) -> AuthSession:
    return _require_owner(session, settings)
