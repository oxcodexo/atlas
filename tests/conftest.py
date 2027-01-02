from __future__ import annotations

import contextlib
import json
import os
import shutil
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


class FakeSandbox:
    """Fakes the internal code runner at its HTTP boundary."""

    def __init__(self) -> None:
        self.status = "passed"
        self.feedback = "All 3 hidden tests passed."
        self.tests_passed = 3
        self.tests_failed = 0
        self.duration_ms = 12
        self.http_status = 200
        self.forbidden_ids: set[str] = set()
        self.raise_connection = False
        self.raise_timeout = False
        self.payload: dict[str, Any] | None = None
        self.requests: list[dict[str, Any]] = []

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content or b"{}"))
        if self.raise_connection:
            raise httpx.ConnectError("connection refused", request=request)
        if self.raise_timeout:
            raise httpx.ReadTimeout("timed out", request=request)
        if self.http_status >= 400:
            return httpx.Response(self.http_status, json={"detail": "sandbox failed"})
        if self.payload is not None:
            return httpx.Response(200, json=self.payload)
        exercise_id = ""
        with contextlib.suppress(ValueError, AttributeError):
            exercise_id = str(json.loads(request.content or b"{}").get("exercise_id") or "")
        if exercise_id in self.forbidden_ids:
            return httpx.Response(404, json={"detail": "not registered"})
        return httpx.Response(
            200,
            json={
                "status": self.status,
                "feedback": self.feedback,
                "tests_passed": self.tests_passed,
                "tests_failed": self.tests_failed,
                "duration_ms": self.duration_ms,
            },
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
        self.raise_timeout = False
        self.chat_status = 200
        self.tool_status = 200
        self.json_status = 200
        self.embedding_status = 200
        self.chat_content: str | None = "OK"
        self.tool_mode = "ok"
        self.json_mode = "ok"
        self.drafting_status = 200
        self.drafting_mode = "ok"
        self.drafting_content: str | None = None
        self.drafting_requests: list[dict[str, Any]] = []
        self.quiz_status = 200
        self.quiz_mode = "ok"
        self.quiz_content: str | None = None
        self.quiz_contents: list[str] = []
        self.quiz_requests: list[dict[str, Any]] = []
        self.judge_status = 200
        self.judge_mode = "high"
        self.judge_content: str | None = None
        self.judge_contents: list[str] = []
        self.judge_requests: list[dict[str, Any]] = []
        self.embedding_mode = "ok"
        self.embedding_dimension = 3
        self.embedding_fn: Callable[[str], list[float]] | None = None
        self.embedding_inputs: list[list[str]] = []
        self.embedding_requests: list[dict[str, Any]] = []
        self.embedding_usage: dict[str, Any] | None = None
        self.chat_requests: list[dict[str, Any]] = []
        self.chat_usage: dict[str, Any] | None = None
        self.chat_response_model = "openai/gpt-4o-mini"
        self.embedding_response_model = "openai/text-embedding-3-small"
        self.requests: list[httpx.Request] = []

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.raise_connection:
            raise httpx.ConnectError("connection refused", request=request)
        if self.raise_timeout:
            raise httpx.ReadTimeout("timed out")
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
            if self.embedding_status >= 400:
                return self._api_error(self.embedding_status)
            return self._embedding(body)
        if path == "/v1/chat/completions":
            self.chat_requests.append(body)
            if "tools" in body:
                if self.tool_status >= 400:
                    return self._api_error(self.tool_status)
                return self._tool_call()
            if "response_format" in body:
                schema = (
                    body["response_format"].get("json_schema", {})
                    if isinstance(body.get("response_format"), dict)
                    else {}
                )
                if isinstance(schema, dict) and schema.get("name") == "atlas_concept_draft":
                    return self._drafting(body)
                if isinstance(schema, dict) and schema.get("name") == "atlas_quiz_generation":
                    return self._quiz(body)
                if isinstance(schema, dict) and schema.get("name") == "atlas_short_answer_judge":
                    return self._judge(body)
                if self.json_status >= 400:
                    return self._api_error(self.json_status)
                return self._json_response()
            if self.chat_status >= 400:
                return self._api_error(self.chat_status)
            return self._chat()
        return httpx.Response(404, json={"error": "unknown fake path"})

    @staticmethod
    def _api_error(status: int) -> httpx.Response:
        return httpx.Response(
            status,
            json={"error": {"message": f"erreur simulée HTTP {status}"}},
        )

    def _usage_payload(self) -> dict[str, Any]:
        return {"usage": self.chat_usage} if self.chat_usage is not None else {}

    def _chat(self) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-doctor",
                "object": "chat.completion",
                "model": self.chat_response_model,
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
                "model": self.chat_response_model,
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
                "model": self.chat_response_model,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    def _drafting(self, body: dict[str, Any]) -> httpx.Response:
        self.drafting_requests.append(body)
        if self.drafting_status >= 400:
            return self._api_error(self.drafting_status)
        if self.drafting_mode == "invalid_json":
            content = "Voici le brouillon, sans JSON."
        elif self.drafting_mode == "missing_citation":
            content = json.dumps(
                {
                    "title": "Uncited concept",
                    "claims": [{"text": "A claim without evidence.", "evidence_ids": []}],
                    "concepts": ["ada.concept.uncited"],
                    "tags": ["uncited"],
                }
            )
        elif self.drafting_mode == "unknown_evidence":
            content = json.dumps(
                {
                    "title": "Invented citation",
                    "claims": [{"text": "A claim.", "evidence_ids": ["E99"]}],
                    "concepts": ["ada.concept.invented"],
                    "tags": ["invented"],
                }
            )
        else:
            content = self.drafting_content or json.dumps(
                {
                    "title": "Draft concept",
                    "claims": [{"text": "A grounded claim.", "evidence_ids": ["E1"]}],
                    "concepts": ["ada.concept.recursion"],
                    "tags": ["recursion"],
                }
            )
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-draft",
                "object": "chat.completion",
                "model": self.chat_response_model,
                **self._usage_payload(),
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    def _quiz(self, body: dict[str, Any]) -> httpx.Response:
        self.quiz_requests.append(body)
        if self.quiz_status >= 400:
            return self._api_error(self.quiz_status)
        request = self._quiz_request(body)
        content = self.quiz_contents.pop(0) if self.quiz_contents else None
        if content is None and self.quiz_content is not None:
            content = self.quiz_content
        if content is None:
            content = self._quiz_response_for(request)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-quiz",
                "object": "chat.completion",
                "model": self.chat_response_model,
                **self._usage_payload(),
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    @staticmethod
    def _quiz_request(body: dict[str, Any]) -> dict[str, Any]:
        messages = body.get("messages")
        if not isinstance(messages, list) or not messages:
            return {}
        content = messages[-1].get("content") if isinstance(messages[-1], dict) else None
        if not isinstance(content, str) or "{" not in content:
            return {}
        try:
            parsed = json.loads(content[content.index("{") :])
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}

    def _quiz_response_for(self, request: dict[str, Any]) -> str:
        concepts = [str(item) for item in request.get("concept_ids") or [] if str(item)]
        evidence = [
            str(item.get("evidence_id"))
            for item in request.get("evidence") or []
            if isinstance(item, dict) and item.get("evidence_id")
        ]
        mode = (
            request.get("mode")
            if request.get("mode") in ("multiple_choice", "numeric", "short_answer")
            else None
        )
        mode = mode or "multiple_choice"
        difficulty = request.get("difficulty")
        if difficulty not in ("easy", "medium", "hard"):
            difficulty = "medium"
        count = request.get("count")
        limit = count if isinstance(count, int) and count > 0 else 5
        evidence_ids = evidence[:1] or []
        if self.quiz_mode == "invalid_json":
            return "Ceci n'est pas du JSON."
        if self.quiz_mode == "invalid_schema":
            return json.dumps({"title": "Broken quiz", "items": [{"prompt": ""}]})
        if self.quiz_mode == "uncovered_concept" and concepts:
            concepts = concepts[:1]
        items: list[dict[str, Any]] = []
        for index, concept in enumerate(concepts or ["ada.concept.quiz"]):
            if index >= limit:
                break
            prompt = f"Question {index + 1} about {concept.rsplit('.', 1)[-1]}."
            if self.quiz_mode == "duplicate_stems":
                prompt = "A duplicate stem."
            if mode == "numeric":
                items.append(
                    {
                        "prompt": prompt,
                        "choices": [],
                        "answer": "3.14",
                        "tolerance": 0.01,
                        "rationale": "The cited source gives the value.",
                        "difficulty": difficulty,
                        "concept_ids": [concept],
                        "evidence_ids": evidence_ids,
                    }
                )
                continue
            if mode == "short_answer":
                items.append(
                    {
                        "prompt": prompt,
                        "choices": [],
                        "answer": (
                            "A recursive function calls itself until it reaches a base case."
                        ),
                        "tolerance": 0,
                        "rationale": "The cited source defines recursion.",
                        "difficulty": difficulty,
                        "concept_ids": [concept],
                        "evidence_ids": evidence_ids,
                        "rubric": [
                            {
                                "id": "C1",
                                "criterion": "Recursion definition",
                                "description": ("Explains that a recursive function calls itself."),
                                "weight": 1,
                            },
                            {
                                "id": "C2",
                                "criterion": "Base case",
                                "description": ("Explains that a base case stops the recursion."),
                                "weight": 1,
                            },
                        ],
                    }
                )
                continue
            choices = [
                {"id": "A", "text": "A recursive call"},
                {"id": "B", "text": "A base case"},
            ]
            answer = "A" if self.quiz_mode != "bad_answer_key" else "Z"
            items.append(
                {
                    "prompt": prompt,
                    "choices": choices,
                    "answer": answer,
                    "tolerance": 0,
                    "rationale": "The cited source defines the concept.",
                    "difficulty": difficulty,
                    "concept_ids": [concept],
                    "evidence_ids": [] if self.quiz_mode == "missing_citation" else evidence_ids,
                }
            )
        if not items:
            items.append(
                {
                    "prompt": "Question.",
                    "choices": [{"id": "A", "text": "One"}, {"id": "B", "text": "Two"}],
                    "answer": "A",
                    "tolerance": 0,
                    "rationale": "Because.",
                    "difficulty": difficulty,
                    "concept_ids": concepts or ["ada.concept.quiz"],
                    "evidence_ids": evidence_ids,
                }
            )
        return json.dumps({"title": "Practice quiz", "items": items}, ensure_ascii=False)

    def _judge(self, body: dict[str, Any]) -> httpx.Response:
        self.judge_requests.append(body)
        if self.judge_status >= 400:
            return self._api_error(self.judge_status)
        request = self._quiz_request(body)
        content = self.judge_contents.pop(0) if self.judge_contents else None
        if content is None and self.judge_content is not None:
            content = self.judge_content
        if content is None:
            content = self._judge_response_for(request)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-judge",
                "object": "chat.completion",
                "model": self.chat_response_model,
                **self._usage_payload(),
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    def _judge_response_for(self, request: dict[str, Any]) -> str:
        if self.judge_mode == "invalid_json":
            return "Ceci n'est pas une évaluation JSON."
        if self.judge_mode == "invalid_schema":
            return json.dumps({"criteria": [], "confidence": 2, "feedback": ""})
        rubric = [item for item in request.get("rubric") or [] if isinstance(item, dict)]
        evidence_ids = [
            str(item.get("evidence_id"))
            for item in request.get("evidence") or []
            if isinstance(item, dict) and item.get("evidence_id")
        ]
        language = request.get("language") if request.get("language") in ("en", "fr") else "en"
        low = self.judge_mode == "low"
        points = 0.4 if low else 1.0
        confidence = 0.2 if low else 0.95
        if language == "fr":
            criterion_feedback = (
                "Le critère est partiellement respecté."
                if low
                else "Le critère est clairement respecté."
            )
            overall = (
                "La réponse est incomplète et doit être précisée."
                if low
                else "La réponse est claire et complète."
            )
        else:
            criterion_feedback = (
                "The criterion is only partly met." if low else "The criterion is clearly met."
            )
            overall = (
                "The answer is incomplete and needs more detail."
                if low
                else "The answer is clear and complete."
            )
        criteria = [
            {
                "criterion_id": str(criterion.get("id") or ""),
                "points": points,
                "feedback": criterion_feedback,
                "evidence_ids": evidence_ids[:1] or ["E1"],
            }
            for criterion in rubric
        ]
        return json.dumps(
            {
                "criteria": criteria,
                "confidence": confidence,
                "feedback": overall,
            },
            ensure_ascii=False,
        )

    def _embedding(self, body: dict[str, Any]) -> httpx.Response:
        self.embedding_requests.append(body)
        raw = body.get("input", [])
        inputs = [raw] if isinstance(raw, str) else [str(item) for item in raw]
        self.embedding_inputs.append(inputs)
        if self.embedding_mode == "empty":
            vectors: list[list[float]] = [[]]
        else:
            vectors = [
                self.embedding_fn(text)
                if self.embedding_fn is not None
                else [0.1] * self.embedding_dimension
                for text in inputs
            ]
        return httpx.Response(
            200,
            json={
                "object": "list",
                "data": [
                    {"object": "embedding", "index": index, "embedding": vector}
                    for index, vector in enumerate(vectors)
                ],
                "model": self.embedding_response_model,
                **({"usage": self.embedding_usage} if self.embedding_usage else {}),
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
        api_docs_enabled=True,
        static_dir=tmp_path_factory.mktemp("static"),
        source_dir=tmp_path_factory.mktemp("sources"),
        wiki_dir=tmp_path_factory.mktemp("wiki"),
        gateway_url="http://gateway:18789",
        gateway_token="gateway-test-token",
        router_url="http://router:20128/v1",
        router_api_key="router-test-key",
        sandbox_url="http://sandbox:8090",
        sandbox_timeout_seconds=5,
        llamaparse_base_url="http://llamaparse",
        llamaparse_poll_seconds=0,
        llamaparse_timeout_seconds=5,
        argon2_time_cost=1,
        argon2_memory_cost=8192,
        argon2_parallelism=1,
        login_max_attempts=3,
    )


@pytest.fixture(autouse=True)
async def clean_database(postgres_url: str, settings: Settings) -> AsyncIterator[None]:
    engine = create_async_engine(postgres_url)
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "TRUNCATE TABLE users, auth_sessions, login_attempts, jobs, "
                "worker_heartbeats, doctor_runs, system_config, chunks, source_pages, "
                "source_batch_items, source_batches, sources, concept_edges, "
                "concept_mastery, wiki_links, wiki_evidence, "
                "wiki_pages, embedding_cache, chunk_embeddings, wiki_page_embeddings, "
                "review_items, quiz_progress, quiz_attempts, quiz_items, quizzes, "
                "audit_log, mcp_tokens, friend_api_keys, oauth_clients, "
                "backup_runs, restore_tests, usage_events "
                "RESTART IDENTITY CASCADE"
            )
        )
    await engine.dispose()
    shutil.rmtree(settings.wiki_dir, ignore_errors=True)
    yield


@pytest.fixture
def fake_upstream() -> FakeUpstream:
    return FakeUpstream()


@pytest.fixture
def fake_sandbox() -> FakeSandbox:
    return FakeSandbox()


@pytest.fixture
async def app(
    settings: Settings,
    clean_database: None,
    fake_upstream: FakeUpstream,
    fake_sandbox: FakeSandbox,
):
    application = create_app(
        settings,
        http_transport=fake_upstream.transport,
        sandbox_transport=fake_sandbox.transport,
    )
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
