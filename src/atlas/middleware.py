"""CSRF and browser security middleware."""

from __future__ import annotations

from urllib.parse import urlparse

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from atlas.config import Settings
from atlas.errors import CsrfError, error_payload

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
CSRF_HEADER = "x-csrf-token"


class CsrfMiddleware(BaseHTTPMiddleware):
    """Double-submit cookie check for every state-changing API request.

    The cookie is readable by the SPA, the header echoes it, and the session
    stores a hash of the same token so a token from another session is not
    accepted by authenticated endpoints.
    """

    def __init__(self, app: object, settings: Settings) -> None:
        super().__init__(app)  # type: ignore[arg-type]
        self.settings = settings

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.method in UNSAFE_METHODS and request.url.path.startswith("/api/"):
            failure = self._check(request)
            if failure is not None:
                return JSONResponse(
                    error_payload(failure),
                    status_code=failure.status_code,
                )
        return await call_next(request)

    def _check(self, request: Request) -> CsrfError | None:
        cookie_token = request.cookies.get(self.settings.csrf_cookie_name, "")
        header_token = request.headers.get(CSRF_HEADER, "")
        if not cookie_token or not header_token or not _tokens_equal(cookie_token, header_token):
            return CsrfError()

        origin = request.headers.get("origin")
        if origin and not self._origin_allowed(request, origin):
            return CsrfError("The request origin is not allowed.")
        return None

    def _origin_allowed(self, request: Request, origin: str) -> bool:
        normalized = origin.rstrip("/")
        if normalized in self.settings.allowed_origins:
            return True
        parsed = urlparse(normalized)
        host = request.headers.get("host", "")
        return bool(parsed.netloc and host and parsed.netloc == host)


def _tokens_equal(left: str, right: str) -> bool:
    from atlas.security import Security

    return Security.tokens_equal(left, right)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        return response


class McpCorsFilterMiddleware:
    """Keep browser CORS headers off the public friend MCP endpoint."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("path") != "/mcp":
            await self.app(scope, receive, send)
            return

        async def send_without_cors(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [
                    (name, value)
                    for name, value in message.get("headers", [])
                    if not name.lower().startswith(b"access-control-")
                ]
            await send(message)

        await self.app(scope, receive, send_without_cors)
