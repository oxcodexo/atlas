from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from asgi_lifespan import LifespanManager

from atlas.config import Settings
from atlas.main import create_app
from atlas.security import Security
from tests.conftest import TEST_PASSWORD, FakeUpstream

PUBLIC_ORIGINS = {
    "public_base_url": "https://study.example.test",
    "control_ui_origin": "https://ctrl.example.test",
    "sandbox_origin": "https://sandbox.example.test",
    "extra_allowed_origins": "https://preview.example.test",
}


@asynccontextmanager
async def public_origin_client(
    settings: Settings,
    fake_upstream: FakeUpstream,
    **updates: Any,
) -> AsyncIterator[httpx.AsyncClient]:
    application = create_app(
        settings.model_copy(update={**PUBLIC_ORIGINS, **updates}),
        http_transport=fake_upstream.transport,
    )
    async with LifespanManager(application):
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client


def test_token_comparison_handles_non_ascii_without_raising() -> None:
    assert Security.tokens_equal("é", "é")
    assert not Security.tokens_equal("é", "e")


async def test_config_endpoint_reports_configured_public_origins(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/config")

    assert response.status_code == 200
    assert response.json() == {
        "public_base_url": "http://127.0.0.1:8000",
        "control_ui_origin": "http://127.0.0.1:18789",
        "sandbox_origin": "http://127.0.0.1:18790",
    }


async def test_config_endpoint_reflects_generic_public_origin_settings(
    settings: Settings, fake_upstream: FakeUpstream
) -> None:
    async with public_origin_client(settings, fake_upstream) as client:
        response = await client.get("/api/config")

    assert response.status_code == 200
    assert response.json() == {
        "public_base_url": "https://study.example.test",
        "control_ui_origin": "https://ctrl.example.test",
        "sandbox_origin": "https://sandbox.example.test",
    }


async def test_cors_accepts_only_configured_origins_without_wildcards(
    settings: Settings, fake_upstream: FakeUpstream
) -> None:
    allowed = [
        "https://study.example.test",
        "https://ctrl.example.test",
        "https://preview.example.test",
    ]
    async with public_origin_client(settings, fake_upstream) as client:
        for origin in allowed:
            response = await client.get("/health", headers={"Origin": origin})
            assert response.status_code == 200
            assert response.headers.get("access-control-allow-origin") == origin
            assert response.headers.get("access-control-allow-origin") != "*"

        sandbox = await client.get("/health", headers={"Origin": "https://sandbox.example.test"})
        assert sandbox.status_code == 200
        assert "access-control-allow-origin" not in sandbox.headers

        arbitrary = await client.get("/health", headers={"Origin": "https://evil.example"})
        assert arbitrary.status_code == 200
        assert "access-control-allow-origin" not in arbitrary.headers

        preflight = await client.options(
            "/api/auth/login",
            headers={
                "Origin": "https://ctrl.example.test",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,x-csrf-token",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == "https://ctrl.example.test"

        rejected = await client.options(
            "/api/auth/login",
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert rejected.status_code == 400
        assert "access-control-allow-origin" not in rejected.headers


async def test_public_api_docs_and_openapi_can_be_disabled(
    settings: Settings, fake_upstream: FakeUpstream
) -> None:
    async with public_origin_client(settings, fake_upstream, api_docs_enabled=False) as client:
        for path in ("/openapi.json", "/docs", "/redoc"):
            response = await client.get(path)
            assert response.status_code == 404, path


async def test_csrf_accepts_configured_public_study_control_ui_and_extra_origins(
    settings: Settings, fake_upstream: FakeUpstream
) -> None:
    async with public_origin_client(settings, fake_upstream) as client:
        for origin in (
            "https://study.example.test",
            "https://ctrl.example.test",
            "https://preview.example.test",
        ):
            token = (await client.get("/api/auth/csrf")).json()["csrf_token"]
            response = await client.post(
                "/api/auth/login",
                json={"username": "student", "password": TEST_PASSWORD},
                headers={"X-CSRF-Token": token, "Origin": origin},
            )
            assert response.status_code == 200, (origin, response.text)

        token = (await client.get("/api/auth/csrf")).json()["csrf_token"]
        rejected = await client.post(
            "/api/auth/login",
            json={"username": "student", "password": TEST_PASSWORD},
            headers={"X-CSRF-Token": token, "Origin": "https://evil.example"},
        )
        assert rejected.status_code == 403
