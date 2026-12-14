from __future__ import annotations

from datetime import UTC, datetime, timedelta

from pydantic import SecretStr
from sqlalchemy import select

from atlas.db import Database
from atlas.models import BackupRun, Job, WorkerHeartbeat
from atlas.worker import BACKUP_JOB_KIND, Worker


async def test_worker_claims_processes_and_records_a_noop_job(settings, database: Database) -> None:
    async with database.session() as session:
        job = Job(kind="noop")
        session.add(job)
        await session.commit()
        job_id = job.id

    worker = Worker(settings, database, worker_id="test-worker")
    assert await worker.run_once() is True

    async with database.session() as session:
        stored = await session.get(Job, job_id)
        assert stored is not None
        assert stored.status == "succeeded"
        assert stored.attempts == 1
        assert stored.finished_at is not None
        assert stored.last_error is None

        heartbeat = await session.get(WorkerHeartbeat, "test-worker")
        assert heartbeat is not None
        age = (datetime.now(UTC) - heartbeat.last_seen_at).total_seconds()
        assert age < 10


async def test_unknown_job_kind_exhausts_retries_and_dies(settings, database: Database) -> None:
    async with database.session() as session:
        job = Job(kind="does-not-exist", max_attempts=1)
        session.add(job)
        await session.commit()
        job_id = job.id

    worker = Worker(settings, database, worker_id="test-worker")
    assert await worker.run_once() is True

    async with database.session() as session:
        stored = await session.get(Job, job_id)
        assert stored is not None
        assert stored.status == "dead"
        assert stored.attempts == 1
        assert stored.last_error is not None
        assert "unknown job kind" in stored.last_error


async def test_future_jobs_are_not_claimed(settings, database: Database) -> None:
    async with database.session() as session:
        session.add(
            Job(
                kind="noop",
                run_after=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        await session.commit()

    worker = Worker(settings, database, worker_id="test-worker")
    assert await worker.run_once() is False

    async with database.session() as session:
        statuses = (await session.scalars(select(Job.status))).all()
    assert statuses == ["queued"]


async def test_backup_job_is_scheduled_once_per_interval(
    settings, database: Database, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "backup_enabled", True)
    monkeypatch.setattr(settings, "backup_restic_password", SecretStr("restic-test-password"))
    worker = Worker(settings, database, worker_id="test-worker")

    await worker._schedule_backup_if_due()
    await worker._schedule_backup_if_due()
    async with database.session() as session:
        jobs = list(await session.scalars(select(Job).where(Job.kind == BACKUP_JOB_KIND)))
    assert len(jobs) == 1
    assert jobs[0].status == "queued"
    assert jobs[0].payload == {"trigger": "scheduled"}

    # A recent successful backup makes the next run wait for the interval.
    async with database.session() as session:
        session.add(
            BackupRun(
                status="succeeded",
                snapshot_id="snap-recent",
                created_at=datetime.now(UTC),
                finished_at=datetime.now(UTC),
            )
        )
        job = await session.get(Job, jobs[0].id)
        assert job is not None
        job.status = "succeeded"
        await session.commit()

    await worker._schedule_backup_if_due()
    async with database.session() as session:
        count = len(list(await session.scalars(select(Job).where(Job.kind == BACKUP_JOB_KIND))))
    assert count == 1
