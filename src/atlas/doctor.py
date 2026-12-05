"""Model doctor: prove that the configured 9Router can support ATLAS.

The doctor is deliberately strict. It calls the configured router once for
chat, tool calling, strict JSON, and embeddings, then checks the embedding
dimension against the value pinned by a previous successful run. There is no
fallback endpoint: a failure is reported with an actionable French message and
the pinned configuration is left untouched.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass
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

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "status": self.status,
            "message": self.message,
            "model": self.model,
            "latency_ms": self.latency_ms,
            "dimension": self.dimension,
            "code": self.code,
        }


class RouterError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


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
                checks.extend(
                    [
                        self._blocked("tool_call", self.settings.chat_model, reason, chat.code),
                        self._blocked("json", self.settings.chat_model, reason, chat.code),
                        self._blocked(
                            "embedding", self.settings.embedding_model, reason, chat.code
                        ),
                        self._blocked(
                            "dimension", self.settings.embedding_model, reason, chat.code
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
            "messages": [
                {
                    "role": "system",
                    "content": "Tu es un test de diagnostic. Réponds uniquement par OK.",
                },
                {"role": "user", "content": "Réponds OK."},
            ],
            "temperature": 0,
            "max_tokens": 16,
        }
        try:
            response = await self._post(client, "/chat/completions", payload)
        except RouterError as exc:
            return self._failure("chat", self.settings.chat_model, exc.code, exc.message, started)

        body = self._json_body(response)
        model = self._model_used(body, self.settings.chat_model)
        if response.status_code >= 400:
            return self._failure(
                "chat",
                model,
                "chat_failed",
                "L'appel de chat a échoué "
                f"(HTTP {response.status_code}). Vérifiez ATLAS_CHAT_MODEL et les "
                f"fournisseurs configurés dans 9Router. Détail : {self._error_detail(response)}",
                started,
            )

        message = self._first_message(body)
        content = message.get("content") if message is not None else None
        if not isinstance(content, str) or not content.strip():
            return self._failure(
                "chat",
                model,
                "chat_empty",
                "9Router a répondu sans contenu texte. Vérifiez le modèle "
                "ATLAS_CHAT_MODEL dans 9Router.",
                started,
            )
        return self._success(
            "chat",
            model,
            "Réponse de chat reçue.",
            started,
        )

    async def _tool_call(self, client: httpx.AsyncClient) -> CheckResult:
        started = time.perf_counter()
        payload = {
            "model": self.settings.chat_model,
            "messages": [
                {
                    "role": "user",
                    "content": (
                        'Appelle l\'outil record_answer avec answer="ok". '
                        "N'écris aucun texte autour."
                    ),
                }
            ],
            "tools": [
                {
                    "type": "function",
                    "function": {
                        "name": "record_answer",
                        "description": "Enregistre une réponse de diagnostic.",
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
            "max_tokens": 128,
        }
        try:
            response = await self._post(client, "/chat/completions", payload)
        except RouterError as exc:
            return self._failure(
                "tool_call", self.settings.chat_model, exc.code, exc.message, started
            )

        body = self._json_body(response)
        model = self._model_used(body, self.settings.chat_model)
        if response.status_code >= 400:
            return self._failure(
                "tool_call",
                model,
                "tool_failed",
                "L'appel d'outil a échoué "
                f"(HTTP {response.status_code}). Vérifiez ATLAS_CHAT_MODEL et le "
                f"fournisseur dans 9Router. Détail : {self._error_detail(response)}",
                started,
            )

        message = self._first_message(body)
        tool_calls = message.get("tool_calls") if message is not None else None
        if not isinstance(tool_calls, list) or not tool_calls:
            return self._failure(
                "tool_call",
                model,
                "tool_missing",
                f"Le modèle {model} n'a pas appelé d'outil. Choisissez "
                "un modèle qui supporte le tool calling dans 9Router.",
                started,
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
                    "Le modèle a appelé l'outil, mais ses arguments ne sont pas le JSON "
                    "attendu. Choisissez un modèle plus fiable pour le tool calling.",
                    started,
                )
            return self._success(
                "tool_call",
                model,
                "Appel d'outil `record_answer` reçu avec des arguments JSON valides.",
                started,
            )

        return self._failure(
            "tool_call",
            model,
            "tool_missing",
            f"Le modèle {model} n'a pas appelé l'outil "
            "`record_answer`. Choisissez un modèle qui supporte le tool calling dans "
            "9Router.",
            started,
        )

    async def _json(self, client: httpx.AsyncClient) -> CheckResult:
        started = time.perf_counter()
        payload = {
            "model": self.settings.chat_model,
            "messages": [
                {
                    "role": "user",
                    "content": (
                        'Renvoie exactement un objet JSON avec status="ok" et count=1. '
                        "Aucun texte autour."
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
            "max_tokens": 64,
        }
        try:
            response = await self._post(client, "/chat/completions", payload)
        except RouterError as exc:
            return self._failure("json", self.settings.chat_model, exc.code, exc.message, started)

        body = self._json_body(response)
        model = self._model_used(body, self.settings.chat_model)
        if response.status_code in {400, 404, 422, 501}:
            return self._failure(
                "json",
                model,
                "json_unsupported",
                "9Router ou le modèle a refusé le format JSON strict "
                f"(HTTP {response.status_code}). Choisissez un modèle compatible avec "
                "`response_format` json_schema. Détail : "
                f"{self._error_detail(response)}",
                started,
            )
        if response.status_code >= 400:
            return self._failure(
                "json",
                model,
                "json_failed",
                f"L'appel JSON a échoué (HTTP {response.status_code}). Détail : "
                f"{self._error_detail(response)}",
                started,
            )

        message = self._first_message(body)
        content = message.get("content") if message is not None else None
        if not isinstance(content, str):
            return self._failure(
                "json",
                model,
                "json_invalid",
                "Le modèle a répondu sans contenu JSON. Choisissez un modèle qui "
                "supporte la sortie structurée.",
                started,
            )
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            return self._failure(
                "json",
                model,
                "json_invalid",
                "Le modèle a répondu, mais le contenu n'est pas un JSON valide. "
                "Choisissez un modèle qui supporte la sortie structurée.",
                started,
            )
        if parsed != {"status": "ok", "count": 1}:
            return self._failure(
                "json",
                model,
                "json_invalid",
                "Le JSON reçu ne respecte pas le schéma strict attendu. Choisissez un "
                "modèle qui supporte la sortie structurée.",
                started,
            )
        return self._success(
            "json",
            model,
            "Réponse JSON stricte valide.",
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
                "embedding", self.settings.embedding_model, exc.code, exc.message, started
            )

        body = self._json_body(response)
        model = self._model_used(body, self.settings.embedding_model)
        if response.status_code >= 400:
            return self._failure(
                "embedding",
                model,
                "embedding_failed",
                "L'appel d'embeddings a échoué "
                f"(HTTP {response.status_code}). Vérifiez ATLAS_EMBEDDING_MODEL et le "
                f"fournisseur d'embeddings dans 9Router. Détail : "
                f"{self._error_detail(response)}",
                started,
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
                "La réponse d'embeddings ne contient pas un vecteur numérique non vide. "
                "Vérifiez ATLAS_EMBEDDING_MODEL dans 9Router.",
                started,
            )

        dimension = len(vector)
        return self._success(
            "embedding",
            model,
            f"Vecteur d'embedding reçu ({dimension} dimensions).",
            started,
            dimension=dimension,
        )

    def _dimension(self, embedding: CheckResult) -> CheckResult:
        started = time.perf_counter()
        model = embedding.model or self.settings.embedding_model
        if embedding.status != PASS or embedding.dimension is None:
            return self._failure(
                "dimension",
                model,
                "dimension_unverified",
                "Dimension non vérifiée : l'appel d'embeddings a échoué.",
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
                f"Le modèle d'embeddings configuré ({self.settings.embedding_model}) "
                f"diffère du modèle épinglé ({self.pinned_embedding_model}). L'ancien "
                "index reste utilisable ; planifiez une réindexation complète avant de "
                "changer de modèle.",
                started,
                dimension=observed,
            )
        if self.expected_dimension is None:
            return self._success(
                "dimension",
                model,
                f"Dimension {observed} observée (première mesure).",
                started,
                dimension=observed,
            )
        if observed != self.expected_dimension:
            return self._failure(
                "dimension",
                model,
                "dimension_mismatch",
                f"Dimension observée {observed}, dimension épinglée "
                f"{self.expected_dimension}. Utilisez le modèle d'embeddings épinglé ou "
                "planifiez une réindexation avant de changer la dimension.",
                started,
                dimension=observed,
            )
        return self._success(
            "dimension",
            model,
            f"Dimension {observed} conforme à la dimension épinglée.",
            started,
            dimension=observed,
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
                "9Router n'a pas répondu dans le délai de "
                f"{self.settings.doctor_timeout_seconds:g} s. Vérifiez la charge du "
                "routeur et du fournisseur configuré.",
            ) from exc
        except httpx.HTTPError as exc:
            raise RouterError(
                "router_unreachable",
                f"9Router est injoignable à {self.settings.router_url}. Vérifiez que le "
                "service `router` tourne et que ATLAS_ROUTER_URL est correct.",
            ) from exc

        if response.status_code in {401, 403}:
            raise RouterError(
                "router_auth_failed",
                f"9Router a refusé la clé API (HTTP {response.status_code}). Vérifiez "
                "ATLAS_ROUTER_API_KEY dans .env puis recréez le service `study`.",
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
        return text[:300] if text else "aucun détail"

    def _success(
        self,
        key: str,
        model: str,
        message: str,
        started: float | None,
        *,
        dimension: int | None = None,
    ) -> CheckResult:
        return CheckResult(
            key=key,
            status=PASS,
            message=message,
            model=model,
            latency_ms=_elapsed_ms(started),
            dimension=dimension,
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
    ) -> CheckResult:
        return CheckResult(
            key=key,
            status=FAIL,
            message=message,
            model=model,
            latency_ms=_elapsed_ms(started),
            dimension=dimension,
            code=code,
        )

    def _blocked(self, key: str, model: str, reason: str, code: str | None) -> CheckResult:
        return CheckResult(
            key=key,
            status=FAIL,
            message=f"Non exécuté : {reason}",
            model=model,
            latency_ms=0,
            code=code,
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
