"""Model doctor: prove that the configured 9Router can support ATLAS.

The doctor is deliberately strict. It calls the configured router once for
chat, tool calling, strict JSON, and embeddings, then checks the embedding
dimension against the value pinned by a previous successful run. There is no
fallback endpoint: every result carries a stable code, interpolation params,
and an English fallback message. The pinned configuration is left untouched on
failure.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.config import Settings
from atlas.db import Database
from atlas.models import DoctorRun, SystemConfig, utcnow

PASS = "pass"
FAIL = "fail"
ROUTER_FAILURES = {"router_auth_failed", "router_unreachable", "router_timeout"}

JSON_PROBE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["ok"]},
        "count": {"type": "integer", "enum": [1]},
    },
    "required": ["status", "count"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class CheckResult:
    key: str
    status: str
    message: str
    model: str | None
    latency_ms: int
    dimension: int | None = None
    code: str | None = None
    params: dict[str, Any] = field(default_factory=dict)
    blocked: bool = False
    technical_detail: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "status": self.status,
            "message": self.message,
            "model": self.model,
            "latency_ms": self.latency_ms,
            "dimension": self.dimension,
            "code": self.code,
            "params": self.params,
            "blocked": self.blocked,
            "technical_detail": self.technical_detail,
        }


class RouterError(Exception):
    def __init__(self, code: str, message: str, params: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.params = params or {}


class ModelDoctor:
    """Runs the five checks against one configured 9Router endpoint."""

    def __init__(
        self,
        settings: Settings,
        *,
        expected_dimension: int | None = None,
        pinned_embedding_model: str | None = None,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.expected_dimension = expected_dimension
        self.pinned_embedding_model = pinned_embedding_model
        self.http_transport = http_transport

    async def run(self) -> list[CheckResult]:
        async with httpx.AsyncClient(
            timeout=self.settings.doctor_timeout_seconds,
            transport=self.http_transport,
        ) as client:
            chat = await self._chat(client)
            checks = [chat]
            if chat.code in ROUTER_FAILURES:
                reason = chat.message
                reason_code = chat.code or "router_unreachable"
                checks.extend(
                    [
                        self._blocked(
                            "tool_call",
                            self.settings.chat_model,
                            reason,
                            reason_code,
                            chat.params,
                        ),
                        self._blocked(
                            "json",
                            self.settings.chat_model,
                            reason,
                            reason_code,
                            chat.params,
                        ),
                        self._blocked(
                            "embedding",
                            self.settings.embedding_model,
                            reason,
                            reason_code,
                            chat.params,
                        ),
                        self._blocked(
                            "dimension",
                            self.settings.embedding_model,
                            reason,
                            reason_code,
                            chat.params,
                        ),
                    ]
                )
                return checks

            checks.append(await self._tool_call(client))
            checks.append(await self._json(client))
            embedding = await self._embedding(client)
            checks.append(embedding)
            checks.append(self._dimension(embedding))
            return checks

    async def _chat(self, client: httpx.AsyncClient) -> CheckResult:
        started = time.perf_counter()
        payload = {
            "model": self.settings.chat_model,
            "stream": False,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are a diagnostic test. Do not call any tools. Reply only with OK."
                    ),
                },
                {"role": "user", "content": "Reply OK."},
            ],
            "temperature": 0,
            "max_tokens": 128,
        }
        try:
            response = await self._post(client, "/chat/completions", payload)
        except RouterError as exc:
            return self._failure(
                "chat",
                self.settings.chat_model,
                exc.code,
                exc.message,
                started,
                params=exc.params,
            )

        body = self._json_body(response)
        model = self._model_used(body, self.settings.chat_model)
        if response.status_code >= 400:
            return self._failure(
                "chat",
                model,
                "chat_failed",
                "The chat call failed "
                f"(HTTP {response.status_code}). Check ATLAS_CHAT_MODEL and the "
                "providers configured in 9Router.",
                started,
                params={"http_status": response.status_code},
                technical_detail=self._error_detail(response),
            )

        message = self._first_message(body)
        content = message.get("content") if message is not None else None
        if not isinstance(content, str) or not content.strip():
            return self._failure(
                "chat",
                model,
                "chat_empty",
                "9Router returned no text content. Check the ATLAS_CHAT_MODEL in 9Router.",
                started,
            )
        return self._success(
            "chat",
            model,
            "doctor.chat.ok",
            "Chat response received.",
            started,
        )

    async def _tool_call(self, client: httpx.AsyncClient) -> CheckResult:
        started = time.perf_counter()
        payload = {
            "model": self.settings.chat_model,
            "stream": False,
            "messages": [
                {
                    "role": "user",
                    "content": (
                        'Call the record_answer tool with answer="ok". '
                        "Do not write any text around it."
                    ),
                }
            ],
            "tools": [
                {
                    "type": "function",
                    "function": {
                        "name": "record_answer",
                        "description": "Records a diagnostic answer.",
                        "parameters": {
                            "type": "object",
                            "properties": {"answer": {"type": "string"}},
                            "required": ["answer"],
                            "additionalProperties": False,
                        },
                    },
                }
            ],
            "tool_choice": "auto",
            "temperature": 0,
            "max_tokens": 512,
        }
        try:
            response = await self._post(client, "/chat/completions", payload)
        except RouterError as exc:
            return self._failure(
                "tool_call",
                self.settings.chat_model,
                exc.code,
                exc.message,
                started,
                params=exc.params,
            )

        body = self._json_body(response)
        model = self._model_used(body, self.settings.chat_model)
        if response.status_code >= 400:
            return self._failure(
                "tool_call",
                model,
                "tool_failed",
                "The tool call failed "
                f"(HTTP {response.status_code}). Check ATLAS_CHAT_MODEL and the "
                "provider in 9Router.",
                started,
                params={"http_status": response.status_code},
                technical_detail=self._error_detail(response),
            )

        message = self._first_message(body)
        tool_calls = message.get("tool_calls") if message is not None else None
        if not isinstance(tool_calls, list) or not tool_calls:
            return self._failure(
                "tool_call",
                model,
                "tool_missing",
                f"The model {model} did not call a tool. Choose "
                "a model that supports tool calling in 9Router.",
                started,
                params={"model": model},
            )

        for call in tool_calls:
            if not isinstance(call, dict):
                continue
            function = call.get("function")
            if not isinstance(function, dict) or function.get("name") != "record_answer":
                continue
            arguments = function.get("arguments")
            if isinstance(arguments, str):
                try:
                    parsed = json.loads(arguments)
                except json.JSONDecodeError:
                    parsed = None
            elif isinstance(arguments, dict):
                parsed = arguments
            else:
                parsed = None
            if not isinstance(parsed, dict) or parsed.get("answer") != "ok":
                return self._failure(
                    "tool_call",
                    model,
                    "tool_invalid_arguments",
                    "The model called the tool, but its arguments were not the expected "
                    "JSON. Choose a more reliable model for tool calling.",
                    started,
                )
            return self._success(
                "tool_call",
                model,
                "doctor.tool_call.ok",
                "Tool call `record_answer` received with valid JSON arguments.",
                started,
            )

        return self._failure(
            "tool_call",
            model,
            "tool_missing",
            f"The model {model} did not call the tool "
            "`record_answer`. Choose a model that supports tool calling in 9Router.",
            started,
            params={"model": model},
        )

    async def _json(self, client: httpx.AsyncClient) -> CheckResult:
        started = time.perf_counter()
        payload = {
            "model": self.settings.chat_model,
            "stream": False,
            "messages": [
                {
                    "role": "user",
                    "content": (
                        'Return exactly one JSON object with status="ok" and count=1. '
                        "Do not call any tools. No text around it."
                    ),
                }
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "atlas_doctor_probe",
                    "strict": True,
                    "schema": JSON_PROBE_SCHEMA,
                },
            },
            "temperature": 0,
            "max_tokens": 1024,
        }
        try:
            response = await self._post(client, "/chat/completions", payload)
        except RouterError as exc:
            return self._failure(
                "json",
                self.settings.chat_model,
                exc.code,
                exc.message,
                started,
                params=exc.params,
            )

        body = self._json_body(response)
        model = self._model_used(body, self.settings.chat_model)
        if response.status_code in {400, 404, 422, 501}:
            return self._failure(
                "json",
                model,
                "json_unsupported",
                "9Router or the model rejected the strict JSON format "
                f"(HTTP {response.status_code}). Choose a model compatible with "
                "`response_format` json_schema.",
                started,
                params={"http_status": response.status_code},
                technical_detail=self._error_detail(response),
            )
        if response.status_code >= 400:
            return self._failure(
                "json",
                model,
                "json_failed",
                f"The JSON call failed (HTTP {response.status_code}).",
                started,
                params={"http_status": response.status_code},
                technical_detail=self._error_detail(response),
            )

        message = self._first_message(body)
        content = message.get("content") if message is not None else None
        if not isinstance(content, str):
            return self._failure(
                "json",
                model,
                "json_invalid",
                "The model returned no JSON content. Choose a model that "
                "supports structured output.",
                started,
            )
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            return self._failure(
                "json",
                model,
                "json_invalid",
                "The model responded, but the content is not valid JSON. "
                "Choose a model that supports structured output.",
                started,
            )
        if parsed != {"status": "ok", "count": 1}:
            return self._failure(
                "json",
                model,
                "json_invalid",
                "The returned JSON does not match the expected strict schema. "
                "Choose a model that supports structured output.",
                started,
            )
        return self._success(
            "json",
            model,
            "doctor.json.ok",
            "Strict JSON response is valid.",
            started,
        )

    async def _embedding(self, client: httpx.AsyncClient) -> CheckResult:
        started = time.perf_counter()
        payload = {
            "model": self.settings.embedding_model,
            "input": ["ATLAS doctor probe"],
        }
        try:
            response = await self._post(client, "/embeddings", payload)
        except RouterError as exc:
            return self._failure(
                "embedding",
                self.settings.embedding_model,
                exc.code,
                exc.message,
                started,
                params=exc.params,
            )

        body = self._json_body(response)
        model = self._model_used(body, self.settings.embedding_model)
        if response.status_code >= 400:
            return self._failure(
                "embedding",
                model,
                "embedding_failed",
                "The embeddings call failed "
                f"(HTTP {response.status_code}). Check ATLAS_EMBEDDING_MODEL and the "
                "embedding provider in 9Router.",
                started,
                params={"http_status": response.status_code},
                technical_detail=self._error_detail(response),
            )

        data = body.get("data") if body is not None else None
        vector: Any = None
        if isinstance(data, list) and data:
            first = data[0]
            if isinstance(first, dict):
                vector = first.get("embedding")
        if (
            not isinstance(vector, list)
            or not vector
            or not all(
                isinstance(value, (int, float)) and not isinstance(value, bool) for value in vector
            )
        ):
            return self._failure(
                "embedding",
                model,
                "embedding_invalid",
                "The embeddings response did not contain a non-empty numeric vector. "
                "Check ATLAS_EMBEDDING_MODEL in 9Router.",
                started,
            )

        dimension = len(vector)
        return self._success(
            "embedding",
            model,
            "doctor.embedding.ok",
            f"Embedding vector received ({dimension} dimensions).",
            started,
            dimension=dimension,
            params={"dimension": dimension},
        )

    def _dimension(self, embedding: CheckResult) -> CheckResult:
        started = time.perf_counter()
        model = embedding.model or self.settings.embedding_model
        if embedding.status != PASS or embedding.dimension is None:
            return self._failure(
                "dimension",
                model,
                "dimension_unverified",
                "Dimension not verified: the embeddings call failed.",
                started,
            )

        observed = embedding.dimension
        if (
            self.pinned_embedding_model is not None
            and self.settings.embedding_model != self.pinned_embedding_model
        ):
            return self._failure(
                "dimension",
                model,
                "embedding_model_changed",
                f"The configured embedding model ({self.settings.embedding_model}) "
                f"differs from the pinned model ({self.pinned_embedding_model}). The "
                "existing index remains usable; plan a full reindex before changing "
                "models.",
                started,
                dimension=observed,
                params={
                    "configured_model": self.settings.embedding_model,
                    "pinned_model": self.pinned_embedding_model,
                },
            )
        if self.expected_dimension is None:
            return self._success(
                "dimension",
                model,
                "doctor.dimension.first_measurement",
                f"Dimension {observed} observed (first measurement).",
                started,
                dimension=observed,
                params={"dimension": observed},
            )
        if observed != self.expected_dimension:
            return self._failure(
                "dimension",
                model,
                "dimension_mismatch",
                f"Observed dimension {observed}, pinned dimension "
                f"{self.expected_dimension}. Use the pinned embedding model or "
                "plan a reindex before changing dimensions.",
                started,
                dimension=observed,
                params={
                    "observed_dimension": observed,
                    "expected_dimension": self.expected_dimension,
                },
            )
        return self._success(
            "dimension",
            model,
            "doctor.dimension.ok",
            f"Dimension {observed} matches the pinned dimension.",
            started,
            dimension=observed,
            params={"dimension": observed, "expected_dimension": self.expected_dimension},
        )

    async def _post(
        self,
        client: httpx.AsyncClient,
        path: str,
        payload: dict[str, Any],
    ) -> httpx.Response:
        url = f"{self.settings.router_url}{path}"
        headers = {}
        if self.settings.router_api_key is not None:
            headers["Authorization"] = f"Bearer {self.settings.router_api_key.get_secret_value()}"
        try:
            response = await client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise RouterError(
                "router_timeout",
                "9Router did not respond within "
                f"{self.settings.doctor_timeout_seconds:g} s. Check the load on the "
                "router and the configured provider.",
                {"timeout_seconds": self.settings.doctor_timeout_seconds},
            ) from exc
        except httpx.HTTPError as exc:
            raise RouterError(
                "router_unreachable",
                f"9Router is unreachable at {self.settings.router_url}. Check that the "
                "`router` service is running and that ATLAS_ROUTER_URL is correct.",
                {"router_url": self.settings.router_url},
            ) from exc

        if response.status_code in {401, 403}:
            raise RouterError(
                "router_auth_failed",
                f"9Router rejected the API key (HTTP {response.status_code}). Check "
                "ATLAS_ROUTER_API_KEY in .env, then recreate the `study` service.",
                {"http_status": response.status_code},
            )
        return response

    @staticmethod
    def _json_body(response: httpx.Response) -> dict[str, Any] | None:
        try:
            body = response.json()
        except ValueError:
            return None
        return body if isinstance(body, dict) else None

    @staticmethod
    def _model_used(body: dict[str, Any] | None, fallback: str) -> str:
        if body is not None:
            model = body.get("model")
            if isinstance(model, str) and model.strip():
                return model.strip()
        return fallback

    @staticmethod
    def _first_message(body: dict[str, Any] | None) -> dict[str, Any] | None:
        if body is None:
            return None
        choices = body.get("choices")
        if not isinstance(choices, list) or not choices:
            return None
        choice = choices[0]
        if not isinstance(choice, dict):
            return None
        message = choice.get("message")
        return message if isinstance(message, dict) else None

    @staticmethod
    def _error_detail(response: httpx.Response) -> str:
        body = ModelDoctor._json_body(response)
        if body is not None:
            error = body.get("error")
            if isinstance(error, dict):
                message = error.get("message")
            elif isinstance(error, str):
                message = error
            else:
                message = None
            if isinstance(message, str) and message.strip():
                return message.strip()[:300]
        text = response.text.strip()
        return text[:300] if text else "no detail"

    def _success(
        self,
        key: str,
        model: str,
        code: str,
        message: str,
        started: float | None,
        *,
        dimension: int | None = None,
        params: dict[str, Any] | None = None,
        technical_detail: str | None = None,
    ) -> CheckResult:
        return CheckResult(
            key=key,
            status=PASS,
            message=message,
            model=model,
            latency_ms=_elapsed_ms(started),
            dimension=dimension,
            code=code,
            params=params or {},
            technical_detail=technical_detail,
        )

    def _failure(
        self,
        key: str,
        model: str,
        code: str,
        message: str,
        started: float | None,
        *,
        dimension: int | None = None,
        params: dict[str, Any] | None = None,
        technical_detail: str | None = None,
    ) -> CheckResult:
        return CheckResult(
            key=key,
            status=FAIL,
            message=message,
            model=model,
            latency_ms=_elapsed_ms(started),
            dimension=dimension,
            code=code,
            params=params or {},
            technical_detail=technical_detail,
        )

    def _blocked(
        self,
        key: str,
        model: str,
        reason: str,
        code: str,
        params: dict[str, Any],
    ) -> CheckResult:
        return CheckResult(
            key=key,
            status=FAIL,
            message=f"Not run: {reason}",
            model=model,
            latency_ms=0,
            code=code,
            params=params,
            blocked=True,
        )


class DoctorRunner:
    """Runs the doctor and persists the run plus the pinned configuration."""

    def __init__(
        self,
        settings: Settings,
        db: Database,
        *,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.http_transport = http_transport

    async def run(self) -> dict[str, Any]:
        pinned_before = await self._read_pinned()
        expected_dimension = self.settings.embedding_dimension
        pinned_embedding_model: str | None = None
        if pinned_before is not None:
            if expected_dimension is None:
                pinned_dimension = pinned_before.get("embedding_dimension")
                if isinstance(pinned_dimension, int) and not isinstance(pinned_dimension, bool):
                    expected_dimension = pinned_dimension
            pinned_model = pinned_before.get("embedding_model")
            if isinstance(pinned_model, str) and pinned_model:
                pinned_embedding_model = pinned_model

        started = utcnow()
        checks = await ModelDoctor(
            self.settings,
            expected_dimension=expected_dimension,
            pinned_embedding_model=pinned_embedding_model,
            http_transport=self.http_transport,
        ).run()
        finished = utcnow()
        status = "passed" if all(check.status == PASS for check in checks) else "failed"
        embedding = next((check for check in checks if check.key == "embedding"), None)
        run = DoctorRun(
            id=uuid.uuid4(),
            status=status,
            chat_model=self.settings.chat_model,
            embedding_model=self.settings.embedding_model,
            embedding_dimension=embedding.dimension if embedding is not None else None,
            checks=[check.as_dict() for check in checks],
            started_at=started,
            finished_at=finished,
        )

        async with self.db.session() as session:
            session.add(run)
            if status == "passed":
                await self._pin(session, run)
            await session.commit()

        pinned = self._pinned_from_run(run) if status == "passed" else pinned_before
        return {"run": _serialize_run(run), "pinned": pinned}

    async def latest(self) -> dict[str, Any]:
        async with self.db.session() as session:
            run = await session.scalar(
                select(DoctorRun).order_by(DoctorRun.finished_at.desc()).limit(1)
            )
        return {
            "run": _serialize_run(run) if run is not None else None,
            "pinned": await self._read_pinned(),
        }

    async def _read_pinned(self) -> dict[str, Any] | None:
        async with self.db.session() as session:
            rows = (await session.scalars(select(SystemConfig))).all()
        values = {row.key: row.value for row in rows}
        if "chat_model" not in values:
            return None
        return {
            "chat_model": values.get("chat_model"),
            "embedding_model": values.get("embedding_model"),
            "embedding_dimension": values.get("embedding_dimension"),
            "run_id": values.get("doctor_run_id"),
            "checked_at": values.get("doctor_checked_at"),
        }

    async def _pin(self, session: AsyncSession, run: DoctorRun) -> None:
        values: dict[str, Any] = {
            "chat_model": run.chat_model,
            "embedding_model": run.embedding_model,
            "embedding_dimension": run.embedding_dimension,
            "doctor_run_id": str(run.id),
            "doctor_checked_at": _iso(run.finished_at),
        }
        for key, value in values.items():
            statement = (
                pg_insert(SystemConfig)
                .values(key=key, value=value)
                .on_conflict_do_update(
                    index_elements=[SystemConfig.key],
                    set_={"value": value, "updated_at": utcnow()},
                )
            )
            await session.execute(statement)

    @staticmethod
    def _pinned_from_run(run: DoctorRun) -> dict[str, Any]:
        return {
            "chat_model": run.chat_model,
            "embedding_model": run.embedding_model,
            "embedding_dimension": run.embedding_dimension,
            "run_id": str(run.id),
            "checked_at": _iso(run.finished_at),
        }


def _serialize_run(run: DoctorRun) -> dict[str, Any]:
    return {
        "id": str(run.id),
        "status": run.status,
        "chat_model": run.chat_model,
        "embedding_model": run.embedding_model,
        "embedding_dimension": run.embedding_dimension,
        "checks": run.checks,
        "started_at": _iso(run.started_at),
        "finished_at": _iso(run.finished_at),
    }


def _elapsed_ms(started: float | None) -> int:
    if started is None:
        return 0
    return int((time.perf_counter() - started) * 1000)


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")
