"""OAuth discovery, consent, and token endpoints for the friend MCP server."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import html
import json
import logging
import re
import secrets
import time
from typing import Any
from urllib.parse import parse_qsl, unquote_plus, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from atlas import oauth
from atlas.config import Settings
from atlas.friend_keys import friend_key_status, resolve_friend_key
from atlas.models import FriendApiKey, OAuthClient
from atlas.oauth_clients import (
    OAuthError,
    is_client_id_url,
    parse_metadata,
    redirect_allowed,
)
from atlas.scopes import COURSE_CODES
from atlas.security import Security

logger = logging.getLogger("atlas.oauth")
router = APIRouter(include_in_schema=False)

CSRF_COOKIE = "atlas_consent_csrf"
REVIEW_TTL_SECONDS = 600
# What the authorization request carries through the consent form.
PARAMS = (
    "response_type",
    "client_id",
    "redirect_uri",
    "code_challenge",
    "code_challenge_method",
    "state",
    "resource",
    "scope",
)
CHALLENGE = re.compile(r"^[A-Za-z0-9_-]{43}$")
PAGE_HEADERS = {
    "Cache-Control": "no-store",
    # No form-action: browsers apply it to the redirect back to the client.
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'"
    ),
}


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def _resource(settings: Settings) -> str:
    return f"{settings.mcp_origin}/mcp"


@router.get("/.well-known/oauth-protected-resource/mcp")
@router.get("/.well-known/oauth-protected-resource")
async def protected_resource(request: Request) -> dict[str, Any]:
    settings = _settings(request)
    return {
        "resource": _resource(settings),
        "authorization_servers": [settings.auth_origin],
        "scopes_supported": list(COURSE_CODES),
        "bearer_methods_supported": ["header"],
    }


@router.get("/.well-known/oauth-authorization-server")
@router.get("/.well-known/openid-configuration")
async def authorization_server(request: Request) -> dict[str, Any]:
    issuer = _settings(request).auth_origin
    return {
        "issuer": issuer,
        "authorization_endpoint": f"{issuer}/authorize",
        "token_endpoint": f"{issuer}/token",
        "registration_endpoint": f"{issuer}/register",
        "client_id_metadata_document_supported": True,
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": [
            "none",
            "client_secret_basic",
            "client_secret_post",
        ],
        "scopes_supported": list(COURSE_CODES),
        "authorization_response_iss_parameter_supported": True,
    }


def _page(body: str, status_code: int = 200) -> HTMLResponse:
    document = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>Connect to ATLAS</title><style>:root{color-scheme:light dark}"
        "body{font-family:system-ui,sans-serif;max-width:28rem;margin:3rem auto;padding:0 1rem}"
        "input,button{font:inherit;padding:.5rem;margin:.25rem 0}"
        "input[type=password]{width:100%;box-sizing:border-box}</style></head>"
        f"<body><h1>Connect to ATLAS</h1>{body}</body></html>"
    )
    return HTMLResponse(document, status_code=status_code, headers=PAGE_HEADERS)


def _error_page(message: str, status_code: int = 400) -> HTMLResponse:
    return _page(f'<p role="alert">{html.escape(message)}</p>', status_code)


def _redirect(settings: Settings, redirect_uri: str, **values: str) -> RedirectResponse:
    parts = urlsplit(redirect_uri)
    query = parse_qsl(parts.query, keep_blank_values=True)
    query += [(name, value) for name, value in values.items() if value]
    query.append(("iss", settings.auth_origin))
    target = urlunsplit(parts._replace(query=urlencode(query)))
    return RedirectResponse(target, status_code=303, headers={"Cache-Control": "no-store"})


def _too_many(request: Request, bucket: str, *, limit: int, window: int) -> int:
    address = request.client.host if request.client else "unknown"
    wait: int = request.app.state.oauth_limiter.retry_after(
        f"{bucket}:{address}", limit=limit, window_seconds=window
    )
    return wait


async def _find_client(request: Request, client_id: str) -> OAuthClient | Response | None:
    """A registered client, or one described by the metadata document it names."""
    if not is_client_id_url(client_id):
        async with request.app.state.db.session() as session:
            return await oauth.find_client(session, client_id)
    settings = _settings(request)
    fetcher = request.app.state.client_metadata
    if not fetcher.cached(client_id):
        wait = _too_many(
            request,
            "metadata",
            limit=settings.oauth_metadata_fetch_max_attempts,
            window=settings.oauth_consent_window_seconds,
        )
        if wait:
            response = _error_page("Too many attempts. Try again later.", 429)
            response.headers["Retry-After"] = str(wait)
            return response
    try:
        metadata = await fetcher.fetch(client_id)
    except OAuthError as exc:
        return _error_page(exc.description)
    return OAuthClient(
        client_id=client_id,
        name=metadata.name,
        redirect_uris=metadata.redirect_uris,
        registration="cimd",
    )


async def _validate(
    request: Request, params: dict[str, str]
) -> tuple[OAuthClient, list[str]] | Response:
    """Return the client and requested courses, or the error response to send."""
    settings = _settings(request)
    client = await _find_client(request, params.get("client_id", ""))
    if isinstance(client, Response):
        return client
    redirect_uri = params.get("redirect_uri", "")
    # Until both are known good there is nowhere safe to redirect.
    if client is None or not redirect_allowed(client.redirect_uris, redirect_uri):
        return _error_page("This application or its return address is not registered.")

    def reject(error: str) -> Response:
        return _redirect(settings, redirect_uri, error=error, state=params.get("state", ""))

    if params.get("response_type") != "code":
        return reject("unsupported_response_type")
    if params.get("code_challenge_method") != "S256" or not CHALLENGE.match(
        params.get("code_challenge", "")
    ):
        return reject("invalid_request")
    if params.get("resource", _resource(settings)) != _resource(settings):
        return reject("invalid_target")
    # Refresh tokens are always issued, so asking for offline access changes nothing.
    scopes = [s for s in params.get("scope", "").split() if s != "offline_access"]
    scopes = scopes or list(COURSE_CODES)
    if not set(scopes) <= set(COURSE_CODES):
        return reject("invalid_scope")
    return client, scopes


def _hidden(values: dict[str, str]) -> str:
    return "".join(
        f'<input type="hidden" name="{name}" value="{html.escape(value)}">'
        for name, value in values.items()
    )


def _sign(settings: Settings, payload: dict[str, Any]) -> str:
    body = base64.urlsafe_b64encode(json.dumps(payload, sort_keys=True).encode()).decode()
    assert settings.secret_key is not None  # validated at startup
    secret = settings.secret_key.get_secret_value()
    mac = hmac.new(secret.encode(), f"oauth-consent:{body}".encode(), hashlib.sha256)
    return f"{body}.{mac.hexdigest()}"


def _unsign(settings: Settings, value: str) -> dict[str, Any] | None:
    body = value.partition(".")[0]
    try:
        payload: dict[str, Any] = json.loads(base64.urlsafe_b64decode(body.encode()))
    except (ValueError, binascii.Error):
        return None
    if not Security.tokens_equal(_sign(settings, payload), value):
        return None
    return payload if payload.get("expires", 0) > time.time() else None


@router.get("/authorize")
async def authorize(request: Request) -> Response:
    pairs = request.query_params.multi_items()
    params = {name: value for name, value in pairs if name in PARAMS}
    if len(params) != len([name for name, _ in pairs if name in PARAMS]):
        return _error_page("The authorization request repeats a parameter.")
    checked = await _validate(request, params)
    if isinstance(checked, Response):
        return checked
    settings = _settings(request)
    token = request.cookies.get(CSRF_COOKIE) or secrets.token_urlsafe(32)
    client = checked[0]
    identity = (
        f"<p>Application identified by {html.escape(urlsplit(client.client_id).netloc)}.</p>"
        if client.registration == "cimd"
        else ""
    )
    response = _page(
        f"<p><strong>{html.escape(client.name)}</strong> wants read-only access to "
        f"shared course material.</p>{identity}"
        '<form method="post" action="/consent">'
        f"{_hidden({**params, 'csrf_token': token})}"
        '<label for="api_key">Your ATLAS API key</label>'
        '<input type="password" id="api_key" name="api_key" autocomplete="off" required>'
        "<button>Continue</button></form>"
    )
    response.set_cookie(
        CSRF_COOKIE,
        token,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.auth_origin.startswith("https://"),
    )
    return response


@router.post("/consent")
async def consent(request: Request) -> Response:
    settings = _settings(request)
    form = {name: str(value) for name, value in (await request.form()).items()}
    cookie = request.cookies.get(CSRF_COOKIE, "")
    origin = request.headers.get("origin")
    if (
        not cookie
        or not Security.tokens_equal(cookie, form.get("csrf_token", ""))
        or (origin is not None and origin != settings.auth_origin)
    ):
        return _error_page("This form has expired. Start again from your application.", 403)
    params = {name: form[name] for name in PARAMS if name in form}
    checked = await _validate(request, params)
    if isinstance(checked, Response):
        return checked
    client, requested = checked
    decision = form.get("decision")

    if decision is None:
        wait = _too_many(
            request,
            "consent",
            limit=settings.oauth_consent_max_attempts,
            window=settings.oauth_consent_window_seconds,
        )
        if wait:
            response = _error_page("Too many attempts. Try again later.", 429)
            response.headers["Retry-After"] = str(wait)
            return response
        async with request.app.state.db.session() as session:
            key = await resolve_friend_key(session, form.get("api_key", "").strip(), touch=False)
            if key is None:
                oauth.audit(session, "oauth.consent_failed", actor="oauth", target=client.client_id)
                await session.commit()
                return _error_page("That API key is not valid. Ask the owner for a new one.")
        courses = [course for course in key.course_scopes if course in requested]
        if not courses:
            return _error_page("This key does not grant any of the requested courses.")
        review = _sign(
            settings,
            {
                "key": str(key.id),
                "courses": courses,
                "params": params,
                "csrf": cookie,
                "expires": int(time.time()) + REVIEW_TTL_SECONDS,
            },
        )
        names = ", ".join(course.upper() for course in courses)
        return _page(
            f"<p>Key: <strong>{html.escape(key.label)}</strong></p>"
            f"<p><strong>{html.escape(client.name)}</strong> will be able to read: {names}.</p>"
            f"<p>You will return to {html.escape(urlsplit(params['redirect_uri']).netloc)}.</p>"
            '<form method="post" action="/consent">'
            f"{_hidden({**params, 'csrf_token': cookie, 'review': review})}"
            '<button name="decision" value="approve">Approve</button> '
            '<button name="decision" value="deny">Deny</button></form>'
        )

    ticket = _unsign(settings, form.get("review", ""))
    if ticket is None or ticket["params"] != params or ticket["csrf"] != cookie:
        return _error_page("This approval has expired. Start again from your application.")
    state = params.get("state", "")
    async with request.app.state.db.session() as session:
        key = await session.get(FriendApiKey, ticket["key"])
        if key is None or friend_key_status(key) != "active":
            return _error_page("That API key is not valid. Ask the owner for a new one.")
        if decision != "approve":
            oauth.audit(
                session,
                "oauth.authorize_denied",
                actor=f"friend:{key.label}",
                target=client.client_id,
                key_id=str(key.id),
                key_label=key.label,
            )
            await session.commit()
            return _redirect(settings, params["redirect_uri"], error="access_denied", state=state)
        courses = [course for course in ticket["courses"] if course in key.course_scopes]
        if not courses:
            return _error_page("This key no longer grants these courses.")
        code = await oauth.issue_code(
            session,
            client=client,
            key=key,
            courses=courses,
            redirect_uri=params["redirect_uri"],
            resource=_resource(settings),
            code_challenge=params["code_challenge"],
            ttl_seconds=settings.oauth_code_seconds,
        )
    return _redirect(settings, params["redirect_uri"], code=code, state=state)


def _client_credentials(request: Request, form: dict[str, str]) -> tuple[str, str]:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "basic":
        return form.get("client_id", ""), form.get("client_secret", "")
    try:
        client_id, _, secret = base64.b64decode(value, validate=True).decode().partition(":")
    except (ValueError, binascii.Error):
        return "", ""
    return unquote_plus(client_id), unquote_plus(secret)


MAX_REGISTRATION_BYTES = 10 * 1024


def _oauth_error(error: str, description: str, status_code: int = 400) -> JSONResponse:
    return JSONResponse(
        {"error": error, "error_description": description},
        status_code=status_code,
        headers={"Cache-Control": "no-store"},
    )


@router.post("/register")
async def register(request: Request) -> Response:
    settings = _settings(request)
    window = settings.oauth_register_window_seconds
    wait = _too_many(
        request, "register", limit=settings.oauth_register_max_attempts, window=window
    ) or request.app.state.oauth_limiter.retry_after(
        "register", limit=settings.oauth_register_global_max_attempts, window_seconds=window
    )
    if wait:
        response = _oauth_error("temporarily_unavailable", "Too many registrations.", 429)
        response.headers["Retry-After"] = str(wait)
        return response
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_REGISTRATION_BYTES:
            return _oauth_error("invalid_client_metadata", "The request is too large.", 413)
    try:
        metadata = parse_metadata(json.loads(body), default_auth_method="client_secret_basic")
    except OAuthError as exc:
        return _oauth_error(exc.error, exc.description)
    except (ValueError, RecursionError):
        return _oauth_error("invalid_client_metadata", "The request is not valid JSON.")
    async with request.app.state.db.session() as session:
        client, secret = await oauth.register_client(session, metadata)
    result: dict[str, Any] = {
        "client_id": client.client_id,
        "client_id_issued_at": int(time.time()),
        "client_name": client.name,
        "redirect_uris": client.redirect_uris,
        "grant_types": metadata.grant_types,
        "response_types": ["code"],
        "token_endpoint_auth_method": metadata.auth_method,
    }
    if secret:
        result.update(client_secret=secret, client_secret_expires_at=0)
    return JSONResponse(result, status_code=201, headers={"Cache-Control": "no-store"})


async def _audit_token_denial(request: Request, client_id: str, error: str) -> None:
    """Best-effort record of a refused token request, capped per address."""
    if _too_many(request, "token-audit", limit=10, window=300):
        return
    try:
        async with request.app.state.db.session() as session:
            # Only a registered ID is recorded: callers can paste secrets anywhere.
            client = await oauth.find_client(session, client_id) if client_id else None
            known = client.client_id if client else "unknown"
            oauth.audit(
                session,
                "oauth.token_denied",
                actor="oauth",
                target=known,
                oauth_client=known,
                error_code=error,
            )
            await session.commit()
    except Exception:
        logger.exception("token denial audit failed")


@router.post("/token")
async def token(request: Request) -> Response:
    settings = _settings(request)
    form = {name: str(value) for name, value in (await request.form()).items()}
    headers = {"Cache-Control": "no-store"}
    client_id = ""
    try:
        grant_type = form.get("grant_type")
        if grant_type not in ("authorization_code", "refresh_token"):
            raise OAuthError("unsupported_grant_type", "That grant type is not supported.")
        client_id, client_secret = _client_credentials(request, form)
        async with request.app.state.db.session() as session:
            client = await oauth.find_client(session, client_id)
            if client is None or (
                client.secret_hash is not None
                and not Security.tokens_equal(
                    client.secret_hash, Security.token_hash(client_secret)
                )
            ):
                raise OAuthError("invalid_client", "Client authentication failed.", 401)
            lifetimes = {
                "access_ttl_seconds": settings.oauth_access_token_seconds,
                "refresh_ttl_seconds": settings.oauth_refresh_token_seconds,
            }
            if grant_type == "refresh_token":
                tokens = await oauth.refresh_tokens(
                    session,
                    client=client,
                    refresh_token=form.get("refresh_token", ""),
                    resource=form.get("resource"),
                    scope=form.get("scope"),
                    **lifetimes,
                )
            else:
                tokens = await oauth.exchange_code(
                    session,
                    client=client,
                    code=form.get("code", ""),
                    redirect_uri=form.get("redirect_uri", ""),
                    verifier=form.get("code_verifier", ""),
                    resource=form.get("resource"),
                    **lifetimes,
                )
    except OAuthError as exc:
        await _audit_token_denial(request, client_id, exc.error)
        return JSONResponse(
            {"error": exc.error, "error_description": exc.description},
            status_code=exc.status_code,
            headers=headers,
        )
    return JSONResponse(
        {
            "access_token": tokens.access_token,
            "refresh_token": tokens.refresh_token,
            "token_type": "Bearer",
            "expires_in": settings.oauth_access_token_seconds,
            "scope": " ".join(tokens.courses),
        },
        headers=headers,
    )
