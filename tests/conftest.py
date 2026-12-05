from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from asgi_lifespan import LifespanManager
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from testcontainers.community.postgres import PostgresContainer

from atlas.config import Settings
from atlas.db import Database
from atlas.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[1]
TEST_PASSWORD = "correct horse battery staple"
TEST_SECRET = "test-secret-key-that-is-long-enough-for-validation"


def run_migrations(database_url: str) -> None:
    env = {
        **os.environ,
        "ATLAS_DATABASE_URL": database_url,
        "ATLAS_SECRET_KEY": TEST_SECRET,
        "ATLAS_ENVIRONMENT": "test",
    }
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=REPO_ROOT,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )


class FakeUpstream:
    """Fakes 9Router and OpenClaw at their HTTP boundary.

    ``router_status`` controls the health endpoint. ``router_api_status``
    controls every OpenAI-compatible call. The chat/tool/JSON/embedding modes
    let a test exercise each doctor failure without a real provider.
    """

    def __init__(self) -> None:
        self.gateway_status = 200
        self.router_status = 200
        self.router_api_status = 200
        self.raise_connection = False
        self.chat_content: str | None = "OK"
        self.tool_mode = "ok"
        self.json_mode = "ok"
        self.embedding_mode = "ok"
        self.embedding_dimension = 3
        self.requests: list[httpx.Request] = []

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.raise_connection:
            raise httpx.ConnectError("connection refused", request=request)
        if request.url.host == "gateway":
            return httpx.Response(self.gateway_status, json={"status": self.gateway_status})
        if request.url.host != "router":
            return httpx.Response(404, json={"error": "unknown fake"})

        path = request.url.path
        if path == "/api/health":
            return httpx.Response(self.router_status, json={"status": self.router_status})
        if self.router_api_status >= 400:
            return httpx.Response(
                self.router_api_status,
                json={"error": {"message": "clé API refusée"}},
            )

        body: dict[str, Any] = json.loads(request.content or b"{}")
        if path == "/v1/embeddings":
            return self._embedding()
        if path == "/v1/chat/completions":
            if "tools" in body:
                return self._tool_call()
            if "response_format" in body:
                return self._json_response()
            return self._chat()
        return httpx.Response(404, json={"error": "unknown fake path"})

    def _chat(self) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-doctor",
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": self.chat_content},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    def _tool_call(self) -> httpx.Response:
        if self.tool_mode == "missing":
            message: dict[str, Any] = {
                "role": "assistant",
                "content": "Je ne peux pas appeler d'outil.",
            }
        else:
            arguments = '{"answer": "ok"}' if self.tool_mode == "ok" else "{not valid json"
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_doctor",
                        "type": "function",
                        "function": {"name": "record_answer", "arguments": arguments},
                    }
                ],
            }
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-doctor-tool",
                "object": "chat.completion",
                "choices": [{"index": 0, "message": message, "finish_reason": "tool_calls"}],
            },
        )

    def _json_response(self) -> httpx.Response:
        if self.json_mode == "unsupported":
            return httpx.Response(
                400,
                json={"error": {"message": "response_format json_schema is not supported"}},
            )
        content = (
            '{"status": "ok", "count": 1}'
            if self.json_mode == "ok"
            else 'Voici le JSON : {"status": "ok", "count": 1}'
        )
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-doctor-json",
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    def _embedding(self) -> httpx.Response:
        if self.embedding_mode == "empty":
            vector: list[float] = []
        else:
            vector = [0.1] * self.embedding_dimension
        return httpx.Response(
            200,
            json={
                "object": "list",
                "data": [{"object": "embedding", "index": 0, "embedding": vector}],
                "model": "text-embedding-test",
            },
        )


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    with PostgresContainer(
        "pgvector/pgvector:pg17",
        driver="asyncpg",
        username="atlas",
        password="atlas",
        dbname="atlas",
    ) as postgres:
        yield postgres.get_connection_url()


@pytest.fixture(scope="session", autouse=True)
def migrated_database(postgres_url: str) -> None:
    run_migrations(postgres_url)


@pytest.fixture(scope="session")
def settings(postgres_url: str, tmp_path_factory: pytest.TempPathFactory) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        database_url=postgres_url,
        secret_key=TEST_SECRET,
        admin_username="student",
        admin_password=TEST_PASSWORD,
        static_dir=tmp_path_factory.mktemp("static"),
        gateway_url="http://gateway:18789",
        gateway_token="gateway-test-token",
        router_url="http://router:20128/v1",
        router_api_key="router-test-key",
        argon2_time_cost=1,
        argon2_memory_cost=8192,
        argon2_parallelism=1,
        login_max_attempts=3,
    )


@pytest.fixture(autouse=True)
async def clean_database(postgres_url: str) -> AsyncIterator[None]:
    engine = create_async_engine(postgres_url)
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "TRUNCATE TABLE users, auth_sessions, login_attempts, jobs, "
                "worker_heartbeats, doctor_runs, system_config RESTART IDENTITY CASCADE"
            )
        )
    await engine.dispose()
    yield


@pytest.fixture
def fake_upstream() -> FakeUpstream:
    return FakeUpstream()


@pytest.fixture
async def app(
    settings: Settings,
    clean_database: None,
    fake_upstream: FakeUpstream,
):
    application = create_app(settings, http_transport=fake_upstream.transport)
    async with LifespanManager(application):
        yield application


@pytest.fixture
async def client(app) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
        yield http


@pytest.fixture
def login() -> Callable[..., Awaitable[httpx.Response]]:
    async def _login(
        client: httpx.AsyncClient,
        username: str = "student",
        password: str = TEST_PASSWORD,
        *,
        csrf_token: str | None = None,
    ) -> httpx.Response:
        token = csrf_token
        if token is None:
            token = (await client.get("/api/auth/csrf")).json()["csrf_token"]
        return await client.post(
            "/api/auth/login",
            json={"username": username, "password": password},
            headers={"X-CSRF-Token": token},
        )

    return _login


@pytest.fixture
async def database(settings: Settings) -> AsyncIterator[Database]:
    db = Database(settings.database_dsn)
    try:
        yield db
    finally:
        await db.dispose()
