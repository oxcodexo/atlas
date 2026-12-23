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
            "trashed_at": isoformat(source.trashed_at),
            "job": job_dict(job),
        }
    )
    if pages is not None:
        body["pages"] = [page_dict(page) for page in pages]
    return body


def _batch_item_status(item: SourceBatchItem, source: Source | None) -> str:
    if source is not None:
        if source.trashed_at is not None:
            return "trashed"
        return source.status
    # A skipped duplicate keeps its terminal state even when the existing
    # source was purged and the nullable link was cleared.
    if item.duplicate_decision == "skip":
        return "skipped"
    if item.duplicate_source_id is not None and item.duplicate_decision is None:
        return "duplicate"
    return "failed"


def _batch_item_state(status: str) -> str:
    return "converting" if status == "processing" else status


def _duplicate_payload(
    item: SourceBatchItem,
    duplicate_source: Source | None,
) -> dict[str, Any] | None:
    if item.duplicate_source_id is None:
        return None
    existing = (
        {
            "existing_source_id": str(duplicate_source.id),
            "existing_source_title": duplicate_source.title,
            "existing_source_course": duplicate_source.course,
            "existing_source_version": duplicate_source.version,
        }
        if duplicate_source is not None
        else {
            "existing_source_id": str(item.duplicate_source_id),
            "existing_source_title": None,
            "existing_source_course": None,
            "existing_source_version": None,
        }
    )
    return {
        **existing,
        "decision": item.duplicate_decision,
        "pending": item.duplicate_decision is None,
    }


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
    if source is not None and source.trashed_at is not None:
        return None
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
    duplicate_source: Source | None = None,
) -> dict[str, Any]:
    status = _batch_item_status(item, source)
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
        "retryable": (
            item.source_id is not None and item.error_code is None and status == "failed"
        ),
        "error": _batch_item_error(item, source, job),
        "duplicate": _duplicate_payload(item, duplicate_source),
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
    duplicate_sources: dict[Any, Source] | None = None,
) -> dict[str, Any]:
    duplicate_lookup = duplicate_sources or {}
    resolved: list[tuple[SourceBatchItem, Source | None, Job | None, Source | None]] = []
    for item in items:
        source = sources.get(item.source_id) if item.source_id is not None else None
        job = (
            jobs.get(source.ingest_job_id)
            if source is not None and source.ingest_job_id is not None
            else None
        )
        duplicate_source = (
            duplicate_lookup.get(item.duplicate_source_id)
            if item.duplicate_source_id is not None
            else None
        )
        resolved.append((item, source, job, duplicate_source))

    in_flight = 0
    pending_duplicates = 0
    ready_count = 0
    failed_count = 0
    any_running = False
    any_done = False
    any_retry_scheduled = False
    for item, source, job, _duplicate_source in resolved:
        status = _batch_item_status(item, source)
        if status == "ready":
            ready_count += 1
        if status == "failed":
            failed_count += 1
        if status == "duplicate":
            pending_duplicates += 1
        active_source = (
            source is not None
            and source.trashed_at is None
            and source.status in ("queued", "processing")
        )
        if active_source or _job_in_flight(job):
            in_flight += 1
        if source is not None and source.trashed_at is None and source.status == "processing":
            any_running = True
        if job is not None and job.status == "running":
            any_running = True
        if job is not None and job.status == "queued" and job.last_error is not None:
            any_retry_scheduled = True
        if status in ("ready", "superseded", "trashed", "skipped"):
            any_done = True

    # Pending duplicate choices keep the batch open so the completion draft waits
    # for every file, while sibling sources ingest and retry independently.
    completed = in_flight == 0 and pending_duplicates == 0
    if completed:
        status = "completed"
    elif any_running or any_done or any_retry_scheduled or pending_duplicates > 0:
        status = "processing"
    else:
        status = "queued"

    ready_sources = [
        source
        for _item, source, _job, _duplicate_source in resolved
        if source is not None and source.trashed_at is None and source.status == "ready"
    ]
    askable_sources = [source for source in ready_sources if may_leave_machine(source.sensitivity)]
    draft_prompt = None
    if completed and askable_sources:
        titles = "; ".join(
            f"{source.title} ({source.course.upper()})" for source in askable_sources
        )
        draft_prompt = f"Help me study the sources I just imported: {titles}."

    moments = [batch.updated_at]
    for item, source, job, _duplicate_source in resolved:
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
        "items": [
            batch_item_dict(
                item,
                source=source,
                job=job,
                duplicate_source=duplicate_source,
            )
            for item, source, job, duplicate_source in resolved
        ],
    }
