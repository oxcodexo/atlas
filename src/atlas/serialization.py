"""JSON serialization shared by the source and system routers."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from atlas.formats import format_for_media_type
from atlas.models import (
    BackupRun,
    Job,
    RestoreTest,
    Source,
    SourceBatch,
    SourceBatchItem,
    SourcePage,
)
from atlas.sensitivity import may_leave_machine


def isoformat(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def job_dict(job: Job | None) -> dict[str, Any] | None:
    if job is None:
        return None
    return {
        "id": str(job.id),
        "kind": job.kind,
        "status": job.status,
        "progress": job.progress,
        "stage": job.stage,
        "attempts": job.attempts,
        "max_attempts": job.max_attempts,
        "last_error": job.last_error,
        "created_at": isoformat(job.created_at),
        "started_at": isoformat(job.started_at),
        "finished_at": isoformat(job.finished_at),
    }


def backup_dict(run: BackupRun | None) -> dict[str, Any] | None:
    if run is None:
        return None
    return {
        "id": str(run.id),
        "trigger": run.trigger,
        "status": run.status,
        "snapshot_id": run.snapshot_id,
        "size_bytes": run.size_bytes,
        "database_bytes": run.database_bytes,
        "wiki_bytes": run.wiki_bytes,
        "sources_bytes": run.sources_bytes,
        "config_bytes": run.config_bytes,
        "error": run.error,
        "created_at": isoformat(run.created_at),
        "finished_at": isoformat(run.finished_at),
        "pruned_at": isoformat(run.pruned_at),
    }


def restore_test_dict(test: RestoreTest | None) -> dict[str, Any] | None:
    if test is None:
        return None
    return {
        "id": str(test.id),
        "backup_run_id": str(test.backup_run_id) if test.backup_run_id else None,
        "status": test.status,
        "details": test.details or {},
        "error": test.error,
        "duration_ms": test.duration_ms,
        "created_at": isoformat(test.created_at),
        "finished_at": isoformat(test.finished_at),
    }


def page_dict(page: SourcePage) -> dict[str, Any]:
    return {
        "id": str(page.id),
        "page_number": page.page_number,
        "engine": page.engine,
        "markdown": page.markdown,
        "text": page.text,
        "quality_score": page.quality_score,
        "quality_status": page.quality_status,
        "language": page.language,
        "width": page.width,
        "height": page.height,
        "blocks": page.blocks or [],
        "created_at": isoformat(page.created_at),
        "updated_at": isoformat(page.updated_at),
    }


def source_summary(source: Source) -> dict[str, Any]:
    """Return the source fields shared by list, detail, and search payloads."""

    return {
        "id": str(source.id),
        "course": source.course,
        "kind": source.kind,
        "sensitivity": source.sensitivity,
        "title": source.title,
        "filename": source.filename,
        "media_type": source.media_type,
        "format": format_for_media_type(source.media_type),
        "version": source.version,
        "page_count": source.page_count,
        "status": source.status,
    }


def source_dict(
    source: Source,
    *,
    job: Job | None = None,
    pages: list[SourcePage] | None = None,
) -> dict[str, Any]:
    body = source_summary(source)
    body.update(
        {
            "document_id": str(source.document_id),
            "sha256": source.sha256,
            "size_bytes": source.size_bytes,
            "created_at": isoformat(source.created_at),
            "updated_at": isoformat(source.updated_at),
            "archived_at": isoformat(source.archived_at),
            "job": job_dict(job),
        }
    )
    if pages is not None:
        body["pages"] = [page_dict(page) for page in pages]
    return body


def _batch_item_status(source: Source | None) -> str:
    if source is None:
        return "failed"
    return source.status


def _batch_item_state(status: str) -> str:
    return "converting" if status == "processing" else status


def _job_in_flight(job: Job | None) -> bool:
    return job is not None and job.status in ("queued", "running")


def _batch_item_error(
    item: SourceBatchItem,
    source: Source | None,
    job: Job | None,
) -> dict[str, Any] | None:
    if item.error_code:
        return {
            "code": item.error_code,
            "message": item.error_message or item.error_code,
            "details": item.error_details or {},
        }
    if source is not None and source.status == "failed":
        return {
            "code": "source.ingestion_failed",
            "message": (job.last_error if job is not None else None) or "Ingestion failed.",
            "details": {
                "source_id": str(source.id),
                "job_id": str(job.id) if job is not None else None,
            },
        }
    return None


def batch_item_dict(
    item: SourceBatchItem,
    *,
    source: Source | None,
    job: Job | None,
) -> dict[str, Any]:
    status = _batch_item_status(source)
    return {
        "id": str(item.id),
        "batch_id": str(item.batch_id),
        "position": item.position,
        "filename": item.filename,
        "title": item.title,
        "course": item.course,
        "kind": item.kind,
        "sensitivity": item.sensitivity,
        "media_type": item.media_type,
        "format": format_for_media_type(item.media_type) if item.media_type else "other",
        "sha256": item.sha256,
        "size_bytes": item.size_bytes,
        "status": status,
        "state": _batch_item_state(status),
        "progress": job.progress if job is not None else 0,
        "stage": job.stage if job is not None else None,
        "retryable": (item.error_code is None and status == "failed"),
        "error": _batch_item_error(item, source, job),
        "source_id": str(source.id) if source is not None else None,
        "source": source_dict(source, job=job) if source is not None else None,
        "job": job_dict(job),
    }


def batch_dict(
    batch: SourceBatch,
    *,
    items: list[SourceBatchItem],
    sources: dict[Any, Source],
    jobs: dict[Any, Job],
) -> dict[str, Any]:
    resolved: list[tuple[SourceBatchItem, Source | None, Job | None]] = []
    for item in items:
        source = sources.get(item.source_id) if item.source_id is not None else None
        job = (
            jobs.get(source.ingest_job_id)
            if source is not None and source.ingest_job_id is not None
            else None
        )
        resolved.append((item, source, job))

    in_flight = 0
    ready_count = 0
    failed_count = 0
    any_running = False
    any_done = False
    any_retry_scheduled = False
    for _item, source, job in resolved:
        status = _batch_item_status(source)
        if status == "ready":
            ready_count += 1
        if status == "failed":
            failed_count += 1
        active_source = source is not None and source.status in ("queued", "processing")
        if active_source or _job_in_flight(job):
            in_flight += 1
        if source is not None and source.status == "processing":
            any_running = True
        if job is not None and job.status == "running":
            any_running = True
        if job is not None and job.status == "queued" and job.last_error is not None:
            any_retry_scheduled = True
        if status in ("ready", "superseded", "archived"):
            any_done = True

    completed = in_flight == 0
    if completed:
        status = "completed"
    elif any_running or any_done or any_retry_scheduled:
        status = "processing"
    else:
        status = "queued"

    ready_sources = [
        source
        for _item, source, _job in resolved
        if source is not None and source.status == "ready"
    ]
    askable_sources = [source for source in ready_sources if may_leave_machine(source.sensitivity)]
    draft_prompt = None
    if completed and askable_sources:
        titles = "; ".join(
            f"{source.title} ({source.course.upper()})" for source in askable_sources
        )
        draft_prompt = f"Help me study the sources I just imported: {titles}."

    moments = [batch.updated_at]
    for item, source, job in resolved:
        moments.append(item.updated_at)
        if source is not None:
            moments.append(source.updated_at)
        if job is not None:
            moments.append(job.updated_at)
    updated_at = max(moment for moment in moments if moment is not None)

    return {
        "id": str(batch.id),
        "default_course": batch.default_course,
        "default_sensitivity": batch.default_sensitivity,
        "status": status,
        "completed": completed,
        "total_count": len(resolved),
        "ready_count": ready_count,
        "failed_count": failed_count,
        "in_flight_count": in_flight,
        "draft_prompt": draft_prompt,
        "created_at": isoformat(batch.created_at),
        "updated_at": isoformat(updated_at),
        "items": [batch_item_dict(item, source=source, job=job) for item, source, job in resolved],
    }
