"""Health checks for every service shown on the system page."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import desc, select, text

from atlas.config import Settings
from atlas.db import Database
from atlas.models import WorkerHeartbeat

OK = "ok"
DEGRADED = "degraded"
DOWN = "down"

Check = dict[str, Any]


class HealthChecker:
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

    async def snapshot(self) -> dict[str, Any]:
        checks: list[Callable[[], Awaitable[Check]]] = [
            self._check_api,
            self._check_database,
            self._check_worker,
            self._check_gateway,
            self._check_router,
        ]
        results = await asyncio.gather(*(check() for check in checks))
        services = {result.pop("service"): result for result in results}
        statuses = {result["status"] for result in services.values()}
        if DOWN in statuses:
            overall = DOWN
        elif DEGRADED in statuses:
            overall = DEGRADED
        else:
            overall = OK
        return {
            "checked_at": _iso(datetime.now(UTC)),
            "overall_status": overall,
            "services": services,
        }

    async def _check_api(self) -> Check:
        return {
            "service": "api",
            "status": OK,
            "detail": "API disponible.",
            "version": self.settings.version,
        }

    async def _check_database(self) -> Check:
        started = time.perf_counter()
        try:
            async with self.db.session() as session:
                await session.execute(text("SELECT 1"))
                revision = await session.scalar(text("SELECT version_num FROM alembic_version"))
        except Exception as exc:  # pragma: no cover - defensive boundary
            return {
                "service": "database",
                "status": DOWN,
                "detail": f"Base de données injoignable : {type(exc).__name__}.",
                "latency_ms": _elapsed_ms(started),
            }
        return {
            "service": "database",
            "status": OK,
            "detail": "Connexion PostgreSQL établie.",
            "migration": revision,
            "latency_ms": _elapsed_ms(started),
        }

    async def _check_worker(self) -> Check:
        try:
            async with self.db.session() as session:
                heartbeat = await session.scalar(
                    select(WorkerHeartbeat).order_by(desc(WorkerHeartbeat.last_seen_at)).limit(1)
                )
        except Exception as exc:  # pragma: no cover - defensive boundary
            return {
                "service": "worker",
                "status": DOWN,
                "detail": f"État du worker illisible : {type(exc).__name__}.",
            }

        if heartbeat is None:
            return {
                "service": "worker",
                "status": DOWN,
                "detail": "Aucun battement de cœur du worker enregistré.",
                "last_seen_at": None,
            }

        age = max(0.0, (datetime.now(UTC) - heartbeat.last_seen_at).total_seconds())
        if age <= self.settings.worker_stale_seconds:
            status = OK
            detail = "Le worker traite la file de tâches."
        elif age <= self.settings.worker_stale_seconds * 2:
            status = DEGRADED
            detail = "Le worker est en retard sur son battement de cœur."
        else:
            status = DOWN
            detail = "Le worker ne répond plus."
        return {
            "service": "worker",
            "status": status,
            "detail": detail,
            "worker_id": heartbeat.worker_id,
            "last_seen_at": _iso(heartbeat.last_seen_at),
            "age_seconds": round(age, 1),
            "version": heartbeat.version,
        }

    async def _check_gateway(self) -> Check:
        headers = {}
        if self.settings.gateway_token is not None:
            headers["Authorization"] = f"Bearer {self.settings.gateway_token.get_secret_value()}"
        return await self._http_check(
            service="gateway",
            url=self.settings.gateway_health_url,
            headers=headers,
            ok_detail="Passerelle OpenClaw joignable.",
            auth_required_detail="Passerelle OpenClaw joignable, authentification refusée.",
            down_detail="Passerelle OpenClaw injoignable.",
        )

    async def _check_router(self) -> Check:
        headers = {}
        if self.settings.router_api_key is not None:
            headers["Authorization"] = f"Bearer {self.settings.router_api_key.get_secret_value()}"
        return await self._http_check(
            service="router",
            url=self.settings.router_health_url,
            headers=headers,
            ok_detail="Routeur 9Router joignable.",
            auth_required_detail="Routeur 9Router joignable, clé API refusée.",
            down_detail="Routeur 9Router injoignable.",
        )

    async def _http_check(
        self,
        *,
        service: str,
        url: str,
        headers: dict[str, str],
        ok_detail: str,
        auth_required_detail: str,
        down_detail: str,
    ) -> Check:
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(
                transport=self.http_transport,
                timeout=self.settings.health_timeout_seconds,
                follow_redirects=True,
            ) as client:
                response = await client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            return {
                "service": service,
                "status": DOWN,
                "detail": down_detail,
                "error": type(exc).__name__,
                "latency_ms": _elapsed_ms(started),
            }

        if response.status_code < 400:
            status = OK
            detail = ok_detail
        elif response.status_code in {401, 403}:
            status = DEGRADED
            detail = auth_required_detail
        else:
            status = DOWN
            detail = down_detail
        return {
            "service": service,
            "status": status,
            "detail": detail,
            "http_status": response.status_code,
            "latency_ms": _elapsed_ms(started),
        }


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")
