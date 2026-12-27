"""Authentication HTTP endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from atlas import auth_service
from atlas.api.deps import (
    get_current_session,
    get_db,
    get_security,
    get_settings,
    require_session_csrf,
)
from atlas.config import Settings
from atlas.language import UserLanguage
from atlas.models import AuthSession, User
from atlas.security import Security

router = APIRouter(prefix="/api/auth", tags=["auth"])

Db = Annotated[AsyncSession, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
SecurityDep = Annotated[Security, Depends(get_security)]


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)


class UserResponse(BaseModel):
    id: int
    username: str
    language: UserLanguage
    is_owner: bool


class LanguageUpdate(BaseModel):
    language: UserLanguage


class SessionResponse(BaseModel):
    user: UserResponse
    csrf_token: str
    expires_at: datetime


class CsrfResponse(BaseModel):
    csrf_token: str


@router.get("/csrf", response_model=CsrfResponse)
async def issue_csrf_token(
    request: Request,
    response: Response,
    settings: SettingsDep,
) -> CsrfResponse:
    token = Security.new_token()
    _set_csrf_cookie(request, response, settings, token)
    return CsrfResponse(csrf_token=token)


@router.post("/login", response_model=SessionResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Db,
    settings: SettingsDep,
    security: SecurityDep,
) -> SessionResponse:
    client_ip = request.client.host if request.client else "unknown"
    user, session_token, csrf_token = await auth_service.authenticate(
        db,
        security,
        settings,
        username=payload.username,
        password=payload.password,
        ip_address=client_ip,
    )
    _set_session_cookie(request, response, settings, session_token)
    _set_csrf_cookie(request, response, settings, csrf_token)
    auth_session = await auth_service.get_active_session(db, session_token)
    assert auth_session is not None
    return SessionResponse(
        user=_user_response(user, settings),
        csrf_token=csrf_token,
        expires_at=auth_session.expires_at,
    )


@router.get("/session", response_model=SessionResponse)
async def read_session(
    request: Request,
    response: Response,
    db: Db,
    settings: SettingsDep,
    session: Annotated[AuthSession, Depends(get_current_session)],
) -> SessionResponse:
    csrf_cookie = request.cookies.get(settings.csrf_cookie_name, "")
    if csrf_cookie and Security.tokens_equal(Security.token_hash(csrf_cookie), session.csrf_hash):
        csrf_token = csrf_cookie
        session.last_seen_at = datetime.now(UTC)
        await db.commit()
    else:
        csrf_token = Security.new_token()
        await auth_service.rotate_csrf_token(db, session, csrf_token)
        _set_csrf_cookie(request, response, settings, csrf_token)

    return SessionResponse(
        user=_user_response(session.user, settings),
        csrf_token=csrf_token,
        expires_at=session.expires_at,
    )


@router.patch("/me", response_model=UserResponse)
async def update_me(
    payload: LanguageUpdate,
    db: Db,
    settings: SettingsDep,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
) -> UserResponse:
    user = await auth_service.update_user_language(db, session.user, payload.language)
    return _user_response(user, settings)


@router.post("/logout", status_code=204)
async def logout(
    request: Request,
    response: Response,
    db: Db,
    settings: SettingsDep,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
) -> Response:
    await auth_service.record_auth_audit(
        db,
        actor=session.user.username,
        action="auth.logout",
    )
    await auth_service.revoke_session(db, session)
    secure = settings.cookie_secure_for(request.url.scheme)
    response.delete_cookie(
        settings.session_cookie_name,
        path="/",
        secure=secure,
        httponly=True,
        samesite="lax",
    )
    response.delete_cookie(
        settings.csrf_cookie_name,
        path="/",
        secure=secure,
        httponly=False,
        samesite="lax",
    )
    response.status_code = 204
    return response


def _user_response(user: User, settings: Settings) -> UserResponse:
    return UserResponse(
        id=user.id,
        username=user.username,
        language=user.language,
        is_owner=user.username == settings.admin_username,
    )


def _set_session_cookie(
    request: Request, response: Response, settings: Settings, token: str
) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure_for(request.url.scheme),
        path="/",
    )


def _set_csrf_cookie(request: Request, response: Response, settings: Settings, token: str) -> None:
    # Readable by the SPA on purpose: the token is echoed in the request header.
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=False,
        samesite="lax",
        secure=settings.cookie_secure_for(request.url.scheme),
        path="/",
    )
