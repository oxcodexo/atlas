"""JSON serialization shared by the source and system routers."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from atlas.formats import format_for_media_type
from atlas.models import Job, Source, SourcePage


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
