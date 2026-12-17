from __future__ import annotations

from datetime import UTC, datetime, timedelta

from pydantic import SecretStr

from atlas.db import Database
from atlas.models import BackupRun, WorkerHeartbeat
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
    assert body["services"]["api"]["code"] == "health.api.ok"
    assert body["services"]["api"]["params"] == {}
    assert body["services"]["api"]["detail"] == "The API is available."
    assert body["services"]["database"]["status"] == "ok"
    assert body["services"]["database"]["code"] == "health.database.ok"
    assert body["services"]["database"]["migration"] == "0018_batch_duplicate_versions"
    assert body["services"]["worker"]["status"] == "ok"
    assert body["services"]["worker"]["code"] == "health.worker.ok"
    assert body["services"]["worker"]["worker_id"] == "test-worker"
    assert body["services"]["gateway"]["status"] == "ok"
    assert body["services"]["gateway"]["code"] == "health.gateway.ok"
    assert body["services"]["router"]["status"] == "ok"
    assert body["services"]["router"]["code"] == "health.router.ok"


async def test_health_reports_missing_and_stale_worker(
    client, login, database: Database, settings
) -> None:
    assert (await login(client)).status_code == 200

    missing = (await client.get("/api/system/health")).json()
    assert missing["services"]["worker"]["status"] == "down"
    assert missing["services"]["worker"]["code"] == "health.worker.missing"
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
    assert body["services"]["gateway"]["code"] == "health.gateway.auth_required"
    assert body["services"]["gateway"]["params"] == {"http_status": 401}
    assert body["services"]["router"]["status"] == "down"
    assert body["services"]["router"]["code"] == "health.router.down"
    assert body["services"]["router"]["params"] == {"http_status": 503}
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
    assert body["services"]["gateway"]["code"] == "health.gateway.unreachable"
    assert body["services"]["gateway"]["params"] == {"error_type": "ConnectError"}
    assert body["services"]["router"]["status"] == "down"
    assert body["services"]["router"]["code"] == "health.router.unreachable"
    assert body["overall_status"] == "down"


async def test_public_liveness_does_not_require_login(client) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


async def test_health_reports_backup_state_when_backups_are_configured(
    client, login, database: Database, settings, monkeypatch
) -> None:
    assert (await login(client)).status_code == 200
    await Worker(settings, database, worker_id="test-worker").heartbeat()
    monkeypatch.setattr(settings, "backup_restic_password", SecretStr("restic-test-password"))

    missing = (await client.get("/api/system/health")).json()
    assert missing["services"]["backup"]["status"] == "degraded"
    assert missing["services"]["backup"]["code"] == "health.backup.missing"

    now = datetime.now(UTC)
    async with database.session() as session:
        session.add(
            BackupRun(
                status="succeeded",
                snapshot_id="snapshot-1",
                size_bytes=2048,
                created_at=now,
                finished_at=now,
            )
        )
        await session.commit()

    body = (await client.get("/api/system/health")).json()
    assert body["services"]["backup"]["status"] == "ok"
    assert body["services"]["backup"]["code"] == "health.backup.ok"
    assert body["services"]["backup"]["last_backup_status"] == "succeeded"
    assert body["services"]["backup"]["size_bytes"] == 2048
    assert body["services"]["backup"]["last_backup_at"].endswith("Z")
