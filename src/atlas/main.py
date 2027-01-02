"""FastAPI application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, cast

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from atlas.api import (
    auth,
    connect,
    friend_keys,
    internal_mcp_token,
    oauth,
    progress,
    quizzes,
    review,
    search,
    sources,
    system,
    wiki,
)
from atlas.api import settings as settings_api
from atlas.auth_service import ensure_admin_user
from atlas.config import Settings, get_settings
from atlas.db import Database
from atlas.embeddings import EmbeddingService
from atlas.errors import ApiError, error_payload
from atlas.friend_limits import TokenBucketLimiter
from atlas.friend_mcp import FriendMCPEndpoint
from atlas.health import HealthChecker
from atlas.logging import configure_logging
from atlas.mcp import MCPEndpoint
from atlas.middleware import CsrfMiddleware, McpCorsFilterMiddleware, SecurityHeadersMiddleware
from atlas.oauth import SlidingWindowLimiter
from atlas.oauth_clients import ClientMetadataFetcher
from atlas.review import ReviewError
from atlas.security import Security
from atlas.wiki import WikiError, WikiService

logger = logging.getLogger("atlas.app")


def create_app(
    settings: Settings | None = None,
    *,
    http_transport: httpx.AsyncBaseTransport | None = None,
    sandbox_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    app_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(app_settings)
        db = Database(app_settings.database_dsn)
        security = Security(app_settings)
        app.state.db = db
        app.state.security = security
        app.state.router_transport = http_transport
        app.state.sandbox_transport = sandbox_transport
        app.state.health_checker = HealthChecker(app_settings, db, http_transport=http_transport)
        app.state.wiki = WikiService(app_settings)
        app.state.embedding = EmbeddingService(app_settings, http_transport=http_transport)
        try:
            async with db.session() as session:
                try:
                    await ensure_admin_user(session, security, app_settings)
                    await app.state.wiki.sync(session)
                except Exception as exc:
                    raise RuntimeError(
                        "database schema is not ready; run `alembic upgrade head`"
                    ) from exc
                try:
                    await app.state.wiki.withdraw_trashed_source_pages(session)
                except Exception:
                    logger.exception("source trash withdrawal reconciliation failed")
                    await session.rollback()
                try:
                    await app.state.embedding.purge_hidden_embeddings(session)
                except Exception:
                    logger.exception("source trash embedding reconciliation failed")
                    await session.rollback()
                try:
                    await app.state.wiki.backfill_source_pages(session)
                except Exception:
                    logger.exception("source page backfill failed")
                try:
                    await app.state.embedding.ensure_index(session)
                except Exception:
                    logger.exception("embedding index check failed")
            logger.info("study service started", extra={"service": "study"})
            async with app.state.mcp.manager.run(), app.state.friend_mcp.manager.run():
                yield
        finally:
            await db.dispose()
            logger.info("study service stopped", extra={"service": "study"})

    docs_enabled = app_settings.api_docs_enabled
    app = FastAPI(
        title=app_settings.app_name,
        version=app_settings.version,
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    app.state.settings = app_settings

    # The last middleware added is the outermost one: security headers also
    # apply to CSRF rejections, and CORS headers apply to both. Only explicitly
    # configured origins are allowed; never reflect an arbitrary Origin.
    app.add_middleware(CsrfMiddleware, settings=app_settings)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Accept", "Authorization", "Content-Type", "X-CSRF-Token"],
    )
    # The public MCP endpoint is not a browser surface; strip any CORS headers
    # the global middleware would otherwise add for configured Study origins.
    app.add_middleware(McpCorsFilterMiddleware)

    app.include_router(auth.router)
    app.include_router(settings_api.router)
    app.include_router(friend_keys.router)
    app.include_router(internal_mcp_token.router)
    app.include_router(connect.router)
    app.include_router(oauth.router)
    app.state.oauth_limiter = SlidingWindowLimiter()
    app.state.client_metadata = ClientMetadataFetcher()
    app.state.friend_rate_limiter = TokenBucketLimiter()
    app.include_router(sources.router)
    app.include_router(search.router)
    app.include_router(wiki.router)
    app.include_router(review.router)
    app.include_router(quizzes.router)
    app.include_router(progress.router)
    app.include_router(system.router)

    mcp = MCPEndpoint(app)
    app.state.mcp = mcp
    friend_mcp = FriendMCPEndpoint(app)
    app.state.friend_mcp = friend_mcp
    app.add_route("/mcp", cast(Any, friend_mcp), include_in_schema=False)
    app.add_route("/mcp/{scope}", cast(Any, mcp), include_in_schema=False)

    @app.get("/health", tags=["system"])
    async def liveness() -> dict[str, str]:
        return {"status": "ok", "service": "atlas-study", "version": app_settings.version}

    @app.get("/api/config", tags=["system"])
    async def public_config() -> dict[str, str]:
        return {
            "public_base_url": app_settings.public_base_url,
            "control_ui_origin": app_settings.control_ui_origin,
            "sandbox_origin": app_settings.sandbox_origin,
        }

    _register_error_handlers(app)
    _mount_frontend(app, app_settings)
    return app


def _register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            error_payload(exc),
            status_code=exc.status_code,
            headers=exc.headers,
        )

    @app.exception_handler(WikiError)
    async def wiki_error_handler(request: Request, exc: WikiError) -> JSONResponse:
        return JSONResponse(
            {
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
            status_code=exc.status_code,
        )

    @app.exception_handler(ReviewError)
    async def review_error_handler(request: Request, exc: ReviewError) -> JSONResponse:
        return JSONResponse(
            {
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
            status_code=exc.status_code,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Do not echo submitted values (including passwords) back in errors.
        errors = [
            {key: value for key, value in error.items() if key in {"loc", "msg", "type"}}
            for error in exc.errors()
        ]
        return JSONResponse(
            {
                "error": {
                    "code": "validation_error",
                    "message": "The request is invalid.",
                    "details": {"errors": jsonable_encoder(errors)},
                }
            },
            status_code=422,
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse | FileResponse:
        if request.url.path.startswith("/api/"):
            details: dict[str, Any] = {"status_code": exc.status_code}
            if exc.detail is not None:
                details["detail"] = jsonable_encoder(exc.detail)
            return JSONResponse(
                {
                    "error": {
                        "code": "http.not_found" if exc.status_code == 404 else "http.error",
                        "message": "The requested resource was not found."
                        if exc.status_code == 404
                        else "The request failed.",
                        "details": details,
                    }
                },
                status_code=exc.status_code,
            )
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


def _mount_frontend(app: FastAPI, settings: Settings) -> None:
    static_dir = settings.static_dir
    if static_dir.is_dir() and (static_dir / "index.html").is_file():
        assets_dir = static_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa_fallback(full_path: str) -> Any:
            if (
                full_path.startswith(("api/", "mcp/", "docs/", "redoc/"))
                or full_path == "mcp"
                or full_path in {"docs", "redoc", "openapi.json"}
            ):
                raise HTTPException(status_code=404, detail="Not Found")
            candidate = (static_dir / full_path).resolve()
            root = static_dir.resolve()
            if candidate.is_file() and candidate.is_relative_to(root):
                return FileResponse(candidate)
            return FileResponse(static_dir / "index.html")

        return

    @app.get("/", include_in_schema=False)
    async def api_root() -> dict[str, str]:
        return {
            "service": "atlas-study",
            "message": "Frontend not built."
            + (" Use /docs for the API." if settings.api_docs_enabled else ""),
        }
