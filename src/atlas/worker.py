"""Postgres-backed job worker.

The queue is deliberately small: one row per job, claimed with
``FOR UPDATE SKIP LOCKED``. No Redis or extra broker is introduced.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
from collections.abc import Awaitable, Callable
from contextlib import suppress
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from atlas.backups import BackupError, BackupService, backup_due
from atlas.config import Settings, get_settings
from atlas.conversion import DoclingConverter
from atlas.db import Database
from atlas.embeddings import EMBEDDING_JOB_KIND, EmbeddingService
from atlas.ingestion import IngestionService
from atlas.llamaparse import LlamaParseClient
from atlas.logging import configure_logging
from atlas.models import BackupRun, Job, WorkerHeartbeat
from atlas.runtime_settings import (
    IngestionRuntimeSettings,
    resolve_ingestion_settings,
)

logger = logging.getLogger("atlas.worker")

BACKUP_JOB_KIND = "system.backup"


def _now() -> datetime:
    return datetime.now(UTC)


class Worker:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        worker_id: str | None = None,
        *,
        converter: DoclingConverter | None = None,
        llamaparse: LlamaParseClient | None = None,
        embedding: EmbeddingService | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.worker_id = worker_id or settings.worker_id or _default_worker_id()
        self.converter = converter
        self.llamaparse = llamaparse
        self.embedding = embedding

    async def heartbeat(self) -> None:
        now = _now()
        async with self.db.session() as session:
            statement = (
                pg_insert(WorkerHeartbeat)
                .values(
                    worker_id=self.worker_id,
                    last_seen_at=now,
                    version=self.settings.version,
                )
                .on_conflict_do_update(
                    index_elements=[WorkerHeartbeat.worker_id],
                    set_={"last_seen_at": now, "version": self.settings.version},
                )
            )
            await session.execute(statement)
            await session.commit()

    async def run_once(self) -> bool:
        await self.heartbeat()
        await self._schedule_backup_if_due()
        job = await self._claim_job()
        if job is None:
            return False
        await self._process(job)
        return True

    async def run_forever(self) -> None:
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for signame in (signal.SIGINT, signal.SIGTERM):
            with suppress(NotImplementedError):  # pragma: no cover - non-Unix platforms
                loop.add_signal_handler(signame, stop.set)

        heartbeat_task = asyncio.create_task(self._heartbeat_loop(stop))
        logger.info("worker started", extra={"worker_id": self.worker_id})
        try:
            while not stop.is_set():
                processed = await self.run_once()
                if not processed:
                    await asyncio.sleep(self.settings.worker_poll_seconds)
        finally:
            stop.set()
            await heartbeat_task
            logger.info("worker stopped", extra={"worker_id": self.worker_id})

    async def _heartbeat_loop(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            await self.heartbeat()
            try:
                await asyncio.wait_for(stop.wait(), timeout=self.settings.worker_heartbeat_seconds)
            except TimeoutError:
                continue

    async def _schedule_backup_if_due(self) -> None:
        if not self.settings.backup_configured:
            return
        now = _now()
        async with self.db.session() as session:
            active = await session.scalar(
                select(Job.id)
                .where(
                    Job.kind == BACKUP_JOB_KIND,
                    Job.status.in_(("queued", "running")),
                )
                .limit(1)
            )
            if active is not None:
                return
            latest = await session.scalar(
                select(BackupRun).order_by(BackupRun.created_at.desc()).limit(1)
            )
            if latest is None:
                due = True
            elif latest.status == "failed":
                due = backup_due(
                    latest.finished_at or latest.created_at,
                    now=now,
                    interval_hours=min(self.settings.backup_interval_hours, 1.0),
                )
            else:
                due = backup_due(
                    latest.finished_at or latest.created_at,
                    now=now,
                    interval_hours=self.settings.backup_interval_hours,
                )
            if not due:
                return
            session.add(
                Job(
                    kind=BACKUP_JOB_KIND,
                    payload={"trigger": "scheduled"},
                )
            )
            await session.commit()

    async def _claim_job(self) -> Job | None:
        now = _now()
        async with self.db.session() as session:
            job = await session.scalar(
                select(Job)
                .where(Job.status == "queued", Job.run_after <= now)
                .order_by(Job.created_at)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if job is None:
                await session.rollback()
                return None
            job.status = "running"
            job.attempts += 1
            job.started_at = now
            await session.commit()
            return job

    async def _process(self, job: Job) -> None:
        started = _now()
        try:
            handler = self._handlers().get(job.kind)
            if handler is None:
                raise ValueError(f"unknown job kind: {job.kind}")
            await handler(job)
        except Exception as exc:
            await self._record_failure(job, exc)
        else:
            async with self.db.session() as session:
                stored = await session.get(Job, job.id)
                if stored is not None:
                    stored.status = "succeeded"
                    stored.finished_at = _now()
                    stored.last_error = None
                    await session.commit()
            logger.info(
                "job succeeded",
                extra={
                    "job_id": str(job.id),
                    "kind": job.kind,
                    "duration_ms": int((_now() - started).total_seconds() * 1000),
                },
            )

    async def _record_failure(self, job: Job, exc: Exception) -> None:
        async with self.db.session() as session:
            stored = await session.get(Job, job.id)
            if stored is None:
                return
            stored.last_error = f"{type(exc).__name__}: {exc}"
            stored.finished_at = _now()
            if stored.attempts >= stored.max_attempts:
                stored.status = "dead"
            else:
                stored.status = "queued"
                stored.run_after = _now() + timedelta(seconds=2**stored.attempts)
                stored.progress = 0
                stored.stage = "retry_scheduled"
            await session.commit()
        logger.error(
            "job failed",
            extra={"job_id": str(job.id), "kind": job.kind},
            exc_info=exc,
        )

    def _handlers(self) -> dict[str, Callable[[Job], Awaitable[None]]]:
        return {
            "noop": self._handle_noop,
            "source.ingest": self._handle_source_ingest,
            EMBEDDING_JOB_KIND: self._handle_reembed,
            BACKUP_JOB_KIND: self._handle_backup,
        }

    async def _handle_backup(self, job: Job) -> None:
        service = BackupService(self.settings, self.db)
        payload = job.payload or {}
        trigger = payload.get("trigger")
        await service.run(trigger=trigger if isinstance(trigger, str) else "scheduled")
        if not self.settings.backup_restore_test:
            return
        try:
            await service.test_restore()
        except BackupError:
            # The backup itself is still usable. The restore-test row records
            # the failure so the system page can surface it.
            logger.exception("restore rehearsal failed")

    async def _handle_noop(self, job: Job) -> None:
        await asyncio.sleep(0)

    def _embedding_service(self) -> EmbeddingService:
        if self.embedding is None:
            raise ValueError("the worker has no embedding service")
        return self.embedding

    async def _handle_reembed(self, job: Job) -> None:
        payload = job.payload or {}
        model = payload.get("model")
        mode = payload.get("mode", "missing")
        if not isinstance(model, str) or not model:
            raise ValueError("the re-embed job has no target model")
        if mode not in {"missing", "full"}:
            raise ValueError(f"unknown re-embed mode: {mode}")
        service = self._embedding_service()
        async with self.db.session() as session:
            await service.reembed(session, target_model=model, mode=mode)

    async def _handle_source_ingest(self, job: Job) -> None:
        runtime = await self._runtime_settings_for(job)
        converter = self.converter or DoclingConverter(
            self.settings,
            formula_enrichment=runtime.formula_enrichment,
        )
        llamaparse = self.llamaparse or LlamaParseClient(
            self.settings,
            fallback_enabled=runtime.llamaparse_fallback_enabled,
        )
        service = IngestionService(
            self.settings,
            self.db,
            converter=converter,
            llamaparse=llamaparse,
            runtime_settings=runtime,
            embedding=self.embedding,
        )
        await service.process(job)

    async def _runtime_settings_for(self, job: Job) -> IngestionRuntimeSettings:
        captured = IngestionRuntimeSettings.from_snapshot(
            (job.payload or {}).get("settings_snapshot")
        )
        if captured is not None:
            return captured

        async with self.db.session() as session:
            resolved = await resolve_ingestion_settings(session, self.settings)
            runtime = resolved.runtime
            stored = await session.get(Job, job.id)
            if stored is not None:
                payload = dict(stored.payload or {})
                payload["settings_snapshot"] = runtime.as_snapshot()
                stored.payload = payload
                await session.commit()
        job.payload = {
            **(job.payload or {}),
            "settings_snapshot": runtime.as_snapshot(),
        }
        return runtime


def _default_worker_id() -> str:
    hostname = os.environ.get("HOSTNAME", "worker")
    return f"{hostname}:{os.getpid()}"


async def run_worker(settings: Settings) -> None:
    configure_logging(settings)
    db = Database(settings.database_dsn)
    try:
        await Worker(
            settings,
            db,
            embedding=EmbeddingService(settings),
        ).run_forever()
    finally:
        await db.dispose()


def main() -> None:
    asyncio.run(run_worker(get_settings()))


if __name__ == "__main__":
    main()
