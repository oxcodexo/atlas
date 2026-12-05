from __future__ import annotations

from datetime import UTC, datetime, timedelta

from atlas.db import Database
from atlas.models import WorkerHeartbeat
from atlas.worker import Worker
from tests.conftest import FakeUpstream


async def test_system_health_reports_every_service_with_timestamp(
    client, login, database: Database, settings
) -> None:
    assert (await login(client)).status_code == 200
    await Worker(settings, database, worker_id="test-worker").heartbeat()

    response = await client.get("/api/system/health")
    assert response.status_code == 200
    body = response.json()

    assert set(body["services"]) == {"api", "database", "worker", "gateway", "router"}
    assert body["overall_status"] == "ok"
    assert body["checked_at"].endswith("Z")
    datetime.fromisoformat(body["checked_at"].replace("Z", "+00:00"))
    assert body["services"]["api"]["status"] == "ok"
    assert body["services"]["database"]["status"] == "ok"
    assert body["services"]["database"]["migration"] == "0003_sources_ingestion"
    assert body["services"]["worker"]["status"] == "ok"
    assert body["services"]["worker"]["worker_id"] == "test-worker"
    assert body["services"]["gateway"]["status"] == "ok"
    assert body["services"]["router"]["status"] == "ok"


async def test_health_reports_missing_and_stale_worker(
    client, login, database: Database, settings
) -> None:
    assert (await login(client)).status_code == 200

    missing = (await client.get("/api/system/health")).json()
    assert missing["services"]["worker"]["status"] == "down"
    assert missing["overall_status"] == "down"

    async with database.session() as session:
        session.add(
            WorkerHeartbeat(
                worker_id="stale-worker",
                last_seen_at=datetime.now(UTC)
                - timedelta(seconds=settings.worker_stale_seconds * 2 + 5),
            )
        )
        await session.commit()

    stale = (await client.get("/api/system/health")).json()
    assert stale["services"]["worker"]["status"] == "down"
    assert stale["services"]["worker"]["last_seen_at"].endswith("Z")


async def test_health_reports_degraded_and_down_upstreams(
    client, login, fake_upstream: FakeUpstream, database: Database, settings
) -> None:
    assert (await login(client)).status_code == 200
    await Worker(settings, database, worker_id="test-worker").heartbeat()

    fake_upstream.gateway_status = 401
    fake_upstream.router_status = 503
    body = (await client.get("/api/system/health")).json()
    assert body["services"]["gateway"]["status"] == "degraded"
    assert body["services"]["router"]["status"] == "down"
    assert body["overall_status"] == "down"

    fake_upstream.gateway_status = 200
    fake_upstream.router_status = 200
    body = (await client.get("/api/system/health")).json()
    assert body["overall_status"] == "ok"

    gateway_request = next(
        request for request in fake_upstream.requests if request.url.host == "gateway"
    )
    router_request = next(
        request for request in fake_upstream.requests if request.url.host == "router"
    )
    assert gateway_request.headers["authorization"] == "Bearer gateway-test-token"
    assert router_request.headers["authorization"] == "Bearer router-test-key"


async def test_health_reports_unreachable_upstreams(
    client, login, fake_upstream: FakeUpstream
) -> None:
    assert (await login(client)).status_code == 200

    fake_upstream.raise_connection = True
    body = (await client.get("/api/system/health")).json()
    assert body["services"]["gateway"]["status"] == "down"
    assert body["services"]["router"]["status"] == "down"
    assert body["overall_status"] == "down"


async def test_public_liveness_does_not_require_login(client) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
