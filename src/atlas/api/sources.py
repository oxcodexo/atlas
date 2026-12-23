"""Source upload, versioning, page access, and Trash lifecycle endpoints."""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy import and_, delete, func, not_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.orm.attributes import flag_modified

from atlas.api.common import actor_name
from atlas.api.deps import get_current_session, get_db, require_session_csrf
from atlas.batch_import import detect_kind, detect_title
from atlas.config import Settings
from atlas.errors import ApiError
from atlas.models import (
    AuditLog,
    AuthSession,
    Chunk,
    ChunkEmbedding,
    Job,
    QuizAttempt,
    ReviewItem,
    Source,
    SourceBatch,
    SourceBatchItem,
    SourcePage,
    WikiEvidence,
    WikiPage,
    WikiPageEmbedding,
    utcnow,
)
from atlas.scopes import COURSE_CODES, SOURCE_KINDS, Course, SourceKind
from atlas.sensitivity import SENSITIVITY_VALUES, Sensitivity, may_leave_machine
from atlas.serialization import batch_dict, page_dict, source_dict
from atlas.storage import (
    SUPPORTED_MEDIA_TYPES,
    EmptyUpload,
    SourceStorage,
    StorageError,
    UnsupportedFileType,
    UploadTooLarge,
    media_type_for,
    safe_filename,
)
from atlas.wiki import WikiService

logger = logging.getLogger("atlas.api.sources")

router = APIRouter(prefix="/api/sources", tags=["sources"])


class DuplicateDecisionRequest(BaseModel):
    decision: Literal["skip", "add_version"]


def _storage(request: Request) -> SourceStorage:
    settings: Settings = request.app.state.settings
    return SourceStorage(settings.source_dir)


def _source_not_found(source_id: uuid.UUID) -> ApiError:
    return ApiError(
        "source.not_found",
        "The requested source was not found.",
        status_code=404,
        details={"source_id": str(source_id)},
    )


async def _load_source(session: AsyncSession, source_id: uuid.UUID) -> Source:
    source = await session.get(Source, source_id)
    if source is None:
        raise _source_not_found(source_id)
    return source


async def _load_sources_by_ids(
    session: AsyncSession, source_ids: list[uuid.UUID]
) -> dict[uuid.UUID, Source]:
    if not source_ids:
        return {}
    return {
        source.id: source
        for source in await session.scalars(select(Source).where(Source.id.in_(source_ids)))
    }


async def _load_job(session: AsyncSession, source: Source) -> Job | None:
    if source.ingest_job_id is None:
        return None
    return await session.get(Job, source.ingest_job_id)


async def _load_pages(session: AsyncSession, source_id: uuid.UUID) -> list[SourcePage]:
    result = await session.scalars(
        select(SourcePage).where(SourcePage.source_id == source_id).order_by(SourcePage.page_number)
    )
    return list(result)


async def _find_by_hash(session: AsyncSession, sha256: str) -> Source | None:
    return await session.scalar(
        select(Source)
        .where(Source.sha256 == sha256, Source.trashed_at.is_(None))
        .order_by(Source.version.desc(), Source.created_at.desc())
        .limit(1)
    )


def _duplicate(source: Source) -> ApiError:
    return ApiError(
        "source.duplicate",
        "This file has already been imported.",
        status_code=409,
        details={"existing_source_id": str(source.id)},
    )


def _source_trashed_error(source: Source) -> ApiError:
    return ApiError(
        "source.trashed",
        "This source is in Trash. Restore it before making changes.",
        status_code=409,
        details={"source_id": str(source.id), "document_id": str(source.document_id)},
    )


def _ensure_not_trashed(source: Source) -> None:
    if source.trashed_at is not None:
        raise _source_trashed_error(source)


async def _load_document_versions(session: AsyncSession, document_id: uuid.UUID) -> list[Source]:
    return list(
        await session.scalars(
            select(Source).where(Source.document_id == document_id).order_by(Source.version)
        )
    )


@dataclass(frozen=True)
class _ReceivedUpload:
    filename: str
    media_type: str
    sha256: str
    size_bytes: int
    storage_path: str


@dataclass(frozen=True)
class _PendingUpload:
    filename: str
    media_type: str
    sha256: str
    size_bytes: int
    temp_path: Path


def _stage_upload(
    file: UploadFile,
    storage: SourceStorage,
    settings: Settings,
    *,
    filename: str,
    media_type: str,
) -> _PendingUpload:
    temp_path = storage.new_temp_path()
    try:
        sha256, size_bytes = storage.write_upload(
            file.file, temp_path, settings.ingestion_max_upload_bytes
        )
    except Exception:
        storage.discard(temp_path)
        raise
    return _PendingUpload(
        filename=filename,
        media_type=media_type,
        sha256=sha256,
        size_bytes=size_bytes,
        temp_path=temp_path,
    )


def _commit_upload(storage: SourceStorage, pending: _PendingUpload) -> _ReceivedUpload:
    try:
        storage_path = storage.commit(pending.temp_path, pending.sha256, pending.filename)
    except Exception:
        storage.discard(pending.temp_path)
        raise
    return _ReceivedUpload(
        filename=pending.filename,
        media_type=pending.media_type,
        sha256=pending.sha256,
        size_bytes=pending.size_bytes,
        storage_path=storage_path,
    )


@dataclass(frozen=True)
class _RowMetadata:
    title: str
    course: str
    kind: str
    sensitivity: str


class _BatchRowError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        media_type: str | None = None,
        sha256: str | None = None,
        size_bytes: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
        self.media_type = media_type
        self.sha256 = sha256
        self.size_bytes = size_bytes


def _parse_batch_items(raw: str | None) -> list[dict[str, Any]]:
    if raw is None or not raw.strip():
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ApiError(
            "source.invalid_metadata",
            "The batch metadata must be valid JSON.",
            status_code=400,
            details={"field": "items"},
        ) from exc
    if not isinstance(parsed, list):
        raise ApiError(
            "source.invalid_metadata",
            "The batch metadata must be a JSON array.",
            status_code=400,
            details={"field": "items"},
        )
    for index, entry in enumerate(parsed):
        if not isinstance(entry, dict):
            raise ApiError(
                "source.invalid_metadata",
                "Each batch metadata entry must be a JSON object.",
                status_code=400,
                details={"field": "items", "index": index},
            )
    return parsed


def _resolve_row_metadata(
    raw: dict[str, Any],
    *,
    default_course: str,
    default_sensitivity: str,
    filename: str,
) -> tuple[_RowMetadata, _BatchRowError | None]:
    title_value = raw.get("title")
    title = title_value.strip() if isinstance(title_value, str) else ""
    if not title:
        title = detect_title(filename)
    title = title[:300]

    error: _BatchRowError | None = None
    course_value = raw.get("course", default_course)
    if isinstance(course_value, str) and course_value in COURSE_CODES:
        course = course_value
    else:
        course = default_course
        error = _BatchRowError(
            "source.invalid_course",
            "Unsupported course override for this file.",
            details={"field": "course", "value": course_value},
        )

    sensitivity_value = raw.get("sensitivity", default_sensitivity)
    if isinstance(sensitivity_value, str) and sensitivity_value in SENSITIVITY_VALUES:
        sensitivity = sensitivity_value
    else:
        sensitivity = default_sensitivity
        if error is None:
            error = _BatchRowError(
                "source.invalid_sensitivity",
                "Unsupported sensitivity override for this file.",
                details={"field": "sensitivity", "value": sensitivity_value},
            )

    kind: str
    kind_value = raw.get("kind")
    if kind_value is None or (isinstance(kind_value, str) and not kind_value.strip()):
        kind = detect_kind(filename)
    elif isinstance(kind_value, str) and kind_value in SOURCE_KINDS:
        kind = kind_value
    else:
        kind = detect_kind(filename)
        if error is None:
            error = _BatchRowError(
                "source.invalid_kind",
                "Unsupported document type override for this file.",
                details={"field": "kind", "value": kind_value},
            )

    return (
        _RowMetadata(
            title=title,
            course=course,
            kind=kind,
            sensitivity=sensitivity,
        ),
        error,
    )


def _batch_item(
    batch_id: uuid.UUID,
    position: int,
    filename: str,
    metadata: _RowMetadata,
    *,
    media_type: str | None = None,
    sha256: str | None = None,
    size_bytes: int | None = None,
    storage_path: str | None = None,
    source_id: uuid.UUID | None = None,
    duplicate_source_id: uuid.UUID | None = None,
    error: _BatchRowError | None = None,
) -> SourceBatchItem:
    return SourceBatchItem(
        id=uuid.uuid4(),
        batch_id=batch_id,
        position=position,
        filename=filename,
        title=metadata.title,
        course=metadata.course,
        kind=metadata.kind,
        sensitivity=metadata.sensitivity,
        media_type=media_type,
        sha256=sha256,
        size_bytes=size_bytes,
        storage_path=storage_path,
        source_id=source_id,
        duplicate_source_id=duplicate_source_id,
        error_code=error.code if error is not None else None,
        error_message=error.message if error is not None else None,
        error_details=error.details if error is not None else {},
    )


async def _receive_batch_upload(
    file: UploadFile,
    db: AsyncSession,
    storage: SourceStorage,
    settings: Settings,
    known_sources: dict[str, Source],
) -> tuple[_ReceivedUpload, Source | None]:
    filename = safe_filename(file.filename)
    try:
        media_type = media_type_for(filename)
    except UnsupportedFileType as exc:
        raise _BatchRowError(
            "source.unsupported_type",
            str(exc),
            details={
                "filename": filename,
                "supported_extensions": sorted(SUPPORTED_MEDIA_TYPES),
            },
        ) from exc

    try:
        pending = _stage_upload(
            file,
            storage,
            settings,
            filename=filename,
            media_type=media_type,
        )
    except EmptyUpload as exc:
        raise _BatchRowError(
            "source.empty",
            str(exc),
            details={"filename": filename},
            media_type=media_type,
            size_bytes=0,
        ) from exc
    except UploadTooLarge as exc:
        raise _BatchRowError(
            "source.too_large",
            str(exc),
            details={
                "max_bytes": settings.ingestion_max_upload_bytes,
                "filename": filename,
            },
            media_type=media_type,
        ) from exc

    existing = known_sources.get(pending.sha256)
    if existing is None:
        existing = await _find_by_hash(db, pending.sha256)
    # Keep duplicate bytes available for a later Add as new version decision;
    # storage is content-addressed, so skip leaves the existing file untouched.
    upload = _commit_upload(storage, pending)
    return upload, existing


async def _load_batch(session: AsyncSession, batch_id: uuid.UUID) -> SourceBatch:
    batch = await session.get(SourceBatch, batch_id)
    if batch is None:
        raise ApiError(
            "source.batch_not_found",
            "The requested import batch was not found.",
            status_code=404,
            details={"batch_id": str(batch_id)},
        )
    return batch


async def _batch_payload(session: AsyncSession, batch: SourceBatch) -> dict[str, Any]:
    items = list(
        await session.scalars(
            select(SourceBatchItem)
            .where(SourceBatchItem.batch_id == batch.id)
            .order_by(SourceBatchItem.position)
        )
    )
    source_ids = [item.source_id for item in items if item.source_id is not None]
    duplicate_source_ids = [
        item.duplicate_source_id for item in items if item.duplicate_source_id is not None
    ]
    sources = await _load_sources_by_ids(session, source_ids)
    duplicate_sources = await _load_sources_by_ids(session, duplicate_source_ids)
    job_ids = [
        source.ingest_job_id for source in sources.values() if source.ingest_job_id is not None
    ]
    jobs: dict[uuid.UUID, Job] = {}
    if job_ids:
        for job in await session.scalars(select(Job).where(Job.id.in_(job_ids))):
            jobs[job.id] = job
    return batch_dict(
        batch,
        items=items,
        sources=sources,
        jobs=jobs,
        duplicate_sources=duplicate_sources,
    )


async def _receive_upload(
    file: UploadFile,
    db: AsyncSession,
    storage: SourceStorage,
    settings: Settings,
) -> _ReceivedUpload:
    filename = safe_filename(file.filename)
    try:
        media_type = media_type_for(filename)
    except UnsupportedFileType as exc:
        raise ApiError(
            "source.unsupported_type",
            str(exc),
            status_code=415,
            details={
                "filename": filename,
                "supported_extensions": sorted(SUPPORTED_MEDIA_TYPES),
            },
        ) from exc

    try:
        pending = _stage_upload(
            file,
            storage,
            settings,
            filename=filename,
            media_type=media_type,
        )
    except EmptyUpload as exc:
        raise ApiError(
            "source.empty",
            str(exc),
            status_code=400,
            details={"filename": filename},
        ) from exc
    except UploadTooLarge as exc:
        raise ApiError(
            "source.too_large",
            str(exc),
            status_code=413,
            details={
                "max_bytes": settings.ingestion_max_upload_bytes,
                "filename": filename,
            },
        ) from exc

    existing = await _find_by_hash(db, pending.sha256)
    if existing is not None:
        storage.discard(pending.temp_path)
        raise _duplicate(existing)

    return _commit_upload(storage, pending)


def _new_source(
    upload: _ReceivedUpload,
    *,
    document_id: uuid.UUID,
    course: str,
    kind: str,
    sensitivity: str,
    title: str,
    version: int,
) -> Source:
    return Source(
        id=uuid.uuid4(),
        document_id=document_id,
        course=course,
        kind=kind,
        sensitivity=sensitivity,
        title=title,
        filename=upload.filename,
        media_type=upload.media_type,
        sha256=upload.sha256,
        size_bytes=upload.size_bytes,
        version=version,
        status="queued",
        storage_path=upload.storage_path,
    )


def _new_ingest_job(source: Source, settings: Settings) -> Job:
    job = Job(
        id=uuid.uuid4(),
        kind="source.ingest",
        payload={"source_id": str(source.id)},
        status="queued",
        max_attempts=settings.ingestion_max_attempts,
        progress=0,
        stage="queued",
    )
    source.ingest_job_id = job.id
    return job


def _queue_ingestion(source: Source, settings: Settings) -> Job:
    job = _new_ingest_job(source, settings)
    source.status = "queued"
    return job


async def _cancel_ingest_jobs(
    session: AsyncSession,
    sources: list[Source],
    now: datetime,
) -> None:
    job_ids = [source.ingest_job_id for source in sources if source.ingest_job_id is not None]
    source_ids = [str(source.id) for source in sources]
    matches = []
    if job_ids:
        matches.append(Job.id.in_(job_ids))
    if source_ids:
        matches.append(Job.payload["source_id"].astext.in_(source_ids))
    if not matches:
        return
    await session.execute(
        update(Job)
        .where(
            Job.kind == "source.ingest",
            Job.status.in_(("queued", "running")),
            or_(*matches),
        )
        .values(
            status="cancelled",
            stage="cancelled",
            finished_at=now,
            updated_at=now,
        )
    )


@router.post("", status_code=201)
async def upload_source(
    request: Request,
    file: Annotated[UploadFile, File()],
    title: Annotated[str, Form(min_length=1, max_length=300)],
    course: Annotated[Course, Form()],
    kind: Annotated[SourceKind, Form()],
    sensitivity: Annotated[Sensitivity, Form()],
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    settings: Settings = request.app.state.settings
    storage = _storage(request)
    upload = await _receive_upload(file, db, storage, settings)

    source = _new_source(
        upload,
        document_id=uuid.uuid4(),
        course=course,
        kind=kind,
        sensitivity=sensitivity,
        title=title.strip(),
        version=1,
    )
    job = _queue_ingestion(source, settings)
    db.add_all([source, job])
    await db.commit()
    await db.refresh(source)
    return source_dict(source, job=job, pages=[])


@router.get("")
async def list_sources(
    db: Annotated[AsyncSession, Depends(get_db)],
    session: Annotated[AuthSession, Depends(get_current_session)],
    view: Literal["active", "trash"] = Query(default="active"),
) -> dict[str, Any]:
    newer = aliased(Source)
    latest_version = (
        select(func.max(newer.version))
        .where(newer.document_id == Source.document_id)
        .correlate(Source)
        .scalar_subquery()
    )
    statement = select(Source).where(Source.version == latest_version)
    if view == "trash":
        statement = statement.where(Source.trashed_at.is_not(None)).order_by(
            Source.trashed_at.desc(), Source.created_at.desc()
        )
    else:
        statement = statement.where(Source.trashed_at.is_(None)).order_by(Source.created_at.desc())
    sources = list(await db.scalars(statement))

    jobs: dict[uuid.UUID, Job] = {}
    job_ids = [source.ingest_job_id for source in sources if source.ingest_job_id is not None]
    if job_ids:
        for job in await db.scalars(select(Job).where(Job.id.in_(job_ids))):
            jobs[job.id] = job
    return {
        "items": [
            source_dict(
                source,
                job=jobs.get(source.ingest_job_id) if source.ingest_job_id else None,
            )
            for source in sources
        ]
    }


@router.post("/batches", status_code=201)
async def create_source_batch(
    request: Request,
    files: Annotated[list[UploadFile], File()],
    default_course: Annotated[Course, Form()],
    default_sensitivity: Annotated[Sensitivity, Form()],
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
    items: Annotated[str | None, Form()] = None,
) -> dict[str, Any]:
    settings: Settings = request.app.state.settings
    storage = _storage(request)
    parsed_items = _parse_batch_items(items)

    batch = SourceBatch(
        id=uuid.uuid4(),
        default_course=default_course,
        default_sensitivity=default_sensitivity,
    )
    batch_items: list[SourceBatchItem] = []
    sources: list[Source] = []
    jobs: list[Job] = []
    known_sources: dict[str, Source] = {}

    for position, file in enumerate(files, start=1):
        filename = safe_filename(file.filename)
        raw = parsed_items[position - 1] if position - 1 < len(parsed_items) else {}
        metadata, metadata_error = _resolve_row_metadata(
            raw,
            default_course=default_course,
            default_sensitivity=default_sensitivity,
            filename=filename,
        )
        if metadata_error is not None:
            try:
                media_type: str | None = media_type_for(filename)
            except UnsupportedFileType:
                media_type = None
            batch_items.append(
                _batch_item(
                    batch.id,
                    position,
                    filename,
                    metadata,
                    media_type=media_type,
                    error=metadata_error,
                )
            )
            continue

        try:
            upload, existing = await _receive_batch_upload(
                file, db, storage, settings, known_sources
            )
        except _BatchRowError as exc:
            batch_items.append(
                _batch_item(
                    batch.id,
                    position,
                    filename,
                    metadata,
                    media_type=exc.media_type,
                    sha256=exc.sha256,
                    size_bytes=exc.size_bytes,
                    error=exc,
                )
            )
            continue

        if existing is not None:
            batch_items.append(
                _batch_item(
                    batch.id,
                    position,
                    filename,
                    metadata,
                    media_type=upload.media_type,
                    sha256=upload.sha256,
                    size_bytes=upload.size_bytes,
                    storage_path=upload.storage_path,
                    duplicate_source_id=existing.id,
                )
            )
            continue

        source = _new_source(
            upload,
            document_id=uuid.uuid4(),
            course=metadata.course,
            kind=metadata.kind,
            sensitivity=metadata.sensitivity,
            title=metadata.title,
            version=1,
        )
        job = _queue_ingestion(source, settings)
        sources.append(source)
        jobs.append(job)
        known_sources[upload.sha256] = source
        batch_items.append(
            _batch_item(
                batch.id,
                position,
                filename,
                metadata,
                media_type=upload.media_type,
                sha256=upload.sha256,
                size_bytes=upload.size_bytes,
                source_id=source.id,
            )
        )

    db.add_all([batch, *batch_items, *sources, *jobs])
    await db.commit()
    return await _batch_payload(db, batch)


@router.get("/batches")
async def list_source_batches(
    db: Annotated[AsyncSession, Depends(get_db)],
    session: Annotated[AuthSession, Depends(get_current_session)],
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    batches = list(
        await db.scalars(select(SourceBatch).order_by(SourceBatch.created_at.desc()).limit(limit))
    )
    return {"items": [await _batch_payload(db, batch) for batch in batches]}


@router.get("/batches/{batch_id}")
async def get_source_batch(
    batch_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    session: Annotated[AuthSession, Depends(get_current_session)],
) -> dict[str, Any]:
    batch = await _load_batch(db, batch_id)
    return await _batch_payload(db, batch)


@router.post("/batches/{batch_id}/items/{item_id}/retry", status_code=202)
async def retry_source_batch_item(
    batch_id: uuid.UUID,
    item_id: uuid.UUID,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    batch = await _load_batch(db, batch_id)
    item = await db.get(SourceBatchItem, item_id)
    if item is None or item.batch_id != batch.id:
        raise ApiError(
            "source.batch_item_not_found",
            "The requested import batch file was not found.",
            status_code=404,
            details={"batch_id": str(batch_id), "item_id": str(item_id)},
        )
    if item.source_id is None:
        raise ApiError(
            "source.batch_item_not_retryable",
            "This file was not stored and cannot be retried.",
            status_code=409,
            details={"item_id": str(item.id), "reason": item.error_code},
        )
    source = await _load_source(db, item.source_id)
    _ensure_not_trashed(source)
    if source.status != "failed":
        raise ApiError(
            "source.batch_item_not_retryable",
            "Only failed files can be retried.",
            status_code=409,
            details={
                "item_id": str(item.id),
                "source_id": str(source.id),
                "status": source.status,
            },
        )

    settings: Settings = request.app.state.settings
    if source.ingest_job_id is not None:
        await db.execute(
            update(Job)
            .where(
                Job.id == source.ingest_job_id,
                Job.status.in_(("queued", "running")),
            )
            .values(status="cancelled", finished_at=utcnow())
        )
    job = _queue_ingestion(source, settings)
    db.add(job)
    await db.commit()
    await db.refresh(source)
    return await _batch_payload(db, batch)


def _resolved_duplicate_metadata(item: SourceBatchItem) -> _RowMetadata:
    metadata, error = _resolve_row_metadata(
        {
            "title": item.title,
            "course": item.course,
            "kind": item.kind,
            "sensitivity": item.sensitivity,
        },
        default_course=item.course,
        default_sensitivity=item.sensitivity,
        filename=item.filename,
    )
    if error is not None:
        raise ApiError(
            error.code,
            error.message,
            status_code=409,
            details={**error.details, "item_id": str(item.id)},
        )
    return metadata


def _duplicate_file_unavailable(item_id: uuid.UUID) -> ApiError:
    return ApiError(
        "source.duplicate_file_unavailable",
        "The duplicate file is no longer available for a new version.",
        status_code=409,
        details={"item_id": str(item_id)},
    )


@router.post("/batches/{batch_id}/items/{item_id}/duplicate", status_code=202)
async def decide_source_batch_duplicate(
    batch_id: uuid.UUID,
    item_id: uuid.UUID,
    payload: DuplicateDecisionRequest,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    batch = await _load_batch(db, batch_id)
    item = await db.scalar(
        select(SourceBatchItem)
        .where(
            SourceBatchItem.id == item_id,
            SourceBatchItem.batch_id == batch.id,
        )
        .with_for_update()
    )
    if item is None:
        raise ApiError(
            "source.batch_item_not_found",
            "The requested import batch file was not found.",
            status_code=404,
            details={"batch_id": str(batch_id), "item_id": str(item_id)},
        )
    if item.duplicate_source_id is None:
        raise ApiError(
            "source.batch_item_not_duplicate",
            "Only content-hash duplicate files can be resolved here.",
            status_code=409,
            details={
                "item_id": str(item.id),
                "error_code": item.error_code,
            },
        )
    if item.duplicate_decision is not None:
        if item.duplicate_decision == payload.decision:
            return await _batch_payload(db, batch)
        raise ApiError(
            "source.duplicate_already_decided",
            "This duplicate file already has a different decision.",
            status_code=409,
            details={
                "item_id": str(item.id),
                "decision": item.duplicate_decision,
            },
        )

    metadata = _resolved_duplicate_metadata(item)
    if payload.decision == "skip":
        item.duplicate_decision = "skip"
        item.duplicate_decided_at = utcnow()
        await db.commit()
        return await _batch_payload(db, batch)

    existing_source = await db.scalar(
        select(Source).where(Source.id == item.duplicate_source_id).with_for_update()
    )
    if existing_source is None:
        raise ApiError(
            "source.duplicate_target_not_found",
            "The existing source for this duplicate was not found.",
            status_code=409,
            details={
                "item_id": str(item.id),
                "existing_source_id": str(item.duplicate_source_id),
            },
        )
    _ensure_not_trashed(existing_source)
    if (
        item.storage_path is None
        or item.media_type is None
        or item.sha256 is None
        or item.size_bytes is None
    ):
        raise _duplicate_file_unavailable(item.id)
    settings: Settings = request.app.state.settings
    try:
        _storage(request).path_for(item.storage_path)
    except StorageError as exc:
        raise _duplicate_file_unavailable(item.id) from exc

    max_version = await db.scalar(
        select(func.max(Source.version)).where(Source.document_id == existing_source.document_id)
    )
    upload = _ReceivedUpload(
        filename=item.filename,
        media_type=item.media_type,
        sha256=item.sha256,
        size_bytes=item.size_bytes,
        storage_path=item.storage_path,
    )
    source = _new_source(
        upload,
        document_id=existing_source.document_id,
        course=metadata.course,
        kind=metadata.kind,
        sensitivity=metadata.sensitivity,
        title=metadata.title,
        version=int(max_version or 0) + 1,
    )
    job = _queue_ingestion(source, settings)
    item.duplicate_decision = "add_version"
    item.duplicate_decided_at = utcnow()
    item.source_id = source.id
    db.add_all([source, job])
    await db.commit()
    await db.refresh(source)
    return await _batch_payload(db, batch)


@router.get("/{source_id}")
async def get_source(
    source_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    session: Annotated[AuthSession, Depends(get_current_session)],
) -> dict[str, Any]:
    source = await _load_source(db, source_id)
    job = await _load_job(db, source)
    pages = await _load_pages(db, source.id)
    return source_dict(source, job=job, pages=pages)


@router.get("/{source_id}/pages")
async def list_pages(
    source_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    session: Annotated[AuthSession, Depends(get_current_session)],
) -> dict[str, Any]:
    source = await _load_source(db, source_id)
    pages = await _load_pages(db, source.id)
    return {"items": [page_dict(page) for page in pages]}


@router.get("/{source_id}/pages/{page_number}")
async def get_page(
    source_id: uuid.UUID,
    page_number: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    session: Annotated[AuthSession, Depends(get_current_session)],
) -> dict[str, Any]:
    await _load_source(db, source_id)
    page = await db.scalar(
        select(SourcePage).where(
            SourcePage.source_id == source_id,
            SourcePage.page_number == page_number,
        )
    )
    if page is None:
        raise ApiError(
            "source.page_not_found",
            "The requested page was not found for this source.",
            status_code=404,
            details={"source_id": str(source_id), "page_number": page_number},
        )
    return page_dict(page)


@router.post("/{source_id}/versions", status_code=201)
async def upload_version(
    source_id: uuid.UUID,
    request: Request,
    file: Annotated[UploadFile, File()],
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    settings: Settings = request.app.state.settings
    base = await _load_source(db, source_id)
    _ensure_not_trashed(base)
    storage = _storage(request)
    upload = await _receive_upload(file, db, storage, settings)

    max_version = await db.scalar(
        select(func.max(Source.version)).where(Source.document_id == base.document_id)
    )
    source = _new_source(
        upload,
        document_id=base.document_id,
        course=base.course,
        kind=base.kind,
        sensitivity=base.sensitivity,
        title=base.title,
        version=int(max_version or 0) + 1,
    )
    job = _queue_ingestion(source, settings)
    db.add_all([source, job])
    await db.commit()
    await db.refresh(source)
    return source_dict(source, job=job, pages=[])


@router.post("/{source_id}/reingest", status_code=202)
async def reingest_source(
    source_id: uuid.UUID,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    settings: Settings = request.app.state.settings
    source = await _load_source(db, source_id)
    _ensure_not_trashed(source)

    if source.ingest_job_id is not None:
        await db.execute(
            update(Job)
            .where(
                Job.id == source.ingest_job_id,
                Job.status.in_(("queued", "running")),
            )
            .values(status="cancelled", finished_at=utcnow())
        )

    job = _queue_ingestion(source, settings)
    db.add(job)
    await db.commit()
    await db.refresh(source)
    return source_dict(source, job=job)


def _source_audit_details(
    source: Source,
    versions: list[Source],
) -> dict[str, Any]:
    return {
        "source_id": str(source.id),
        "document_id": str(source.document_id),
        "versions": [
            {
                "source_id": str(version.id),
                "version": version.version,
                "status": version.status,
                "title": version.title,
                "filename": version.filename,
            }
            for version in versions
        ],
    }


async def _republish_wiki_source_page(
    request: Request,
    db: AsyncSession,
    document_id: uuid.UUID,
    *,
    actor: str,
) -> str | None:
    wiki: WikiService = request.app.state.wiki
    versions = await _load_document_versions(db, document_id)
    for source in sorted(versions, key=lambda version: version.version, reverse=True):
        if source.status != "ready" or not may_leave_machine(source.sensitivity):
            continue
        pages = await _load_pages(db, source.id)
        if not pages:
            continue
        page, _, _ = await wiki.upsert_source_page(
            db,
            source=source,
            pages=pages,
            actor=actor,
        )
        return page.id
    return None


async def _index_restored_sources(
    request: Request,
    db: AsyncSession,
    versions: list[Source],
) -> None:
    embedding = request.app.state.embedding
    for source in versions:
        if source.status != "ready" or not may_leave_machine(source.sensitivity):
            continue
        try:
            await embedding.index_source(db, source.id)
        except Exception:
            logger.exception(
                "restored source embedding failed",
                extra={"source_id": str(source.id)},
            )
            await embedding.queue_missing_after_failure(db)


async def _index_restored_page(request: Request, db: AsyncSession, page_id: str) -> None:
    embedding = request.app.state.embedding
    try:
        await embedding.index_page(db, page_id)
    except Exception:
        logger.exception(
            "restored wiki page embedding failed",
            extra={"page_id": page_id},
        )
        await embedding.queue_missing_after_failure(db)


@router.post("/{source_id}/trash")
async def trash_source(
    source_id: uuid.UUID,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    actor = await actor_name(db, session)
    source = await _load_source(db, source_id)
    versions = await _load_document_versions(db, source.document_id)

    if source.trashed_at is None:
        now = utcnow()
        for version in versions:
            if version.trashed_at is None:
                version.trashed_at = now
        await _cancel_ingest_jobs(db, versions, now)
        db.add(
            AuditLog(
                actor=actor,
                action="source.trash",
                target_type="source",
                target_id=str(source.id),
                details=_source_audit_details(source, versions),
            )
        )
        await db.commit()

    # Withdrawal and embedding cleanup stay idempotent so a repeat call or a
    # retry after a partial failure still converges on hidden material.
    page = None
    try:
        page, _ = await request.app.state.wiki.withdraw_source_page(
            db,
            source,
            actor=actor,
        )
    except Exception:
        logger.exception(
            "withdrawing wiki source page failed",
            extra={"source_id": str(source.id), "document_id": str(source.document_id)},
        )
        await db.rollback()
        source = await _load_source(db, source_id)
        versions = await _load_document_versions(db, source.document_id)

    version_ids = [version.id for version in versions]
    await db.execute(
        delete(ChunkEmbedding).where(
            ChunkEmbedding.chunk_id.in_(select(Chunk.id).where(Chunk.source_id.in_(version_ids)))
        )
    )
    wiki_page_id = (
        page.id
        if page is not None
        else await db.scalar(
            select(WikiPage.id)
            .where(
                WikiPage.type == "source",
                WikiPage.frontmatter["source_document_id"].astext == str(source.document_id),
            )
            .limit(1)
        )
    )
    if wiki_page_id is not None:
        await db.execute(delete(WikiPageEmbedding).where(WikiPageEmbedding.page_id == wiki_page_id))
    await db.commit()

    job = await _load_job(db, source)
    return source_dict(source, job=job)


@router.post("/{source_id}/restore")
async def restore_source(
    source_id: uuid.UUID,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    actor = await actor_name(db, session)
    settings: Settings = request.app.state.settings
    source = await _load_source(db, source_id)
    versions = await _load_document_versions(db, source.document_id)

    if any(version.trashed_at is not None for version in versions):
        # Snapshot the prior lifecycle states before requeueing anything so
        # the audit row records what Restore recovered.
        details = _source_audit_details(source, versions)
        requeued: list[Source] = []
        for version in versions:
            version.trashed_at = None
            if version.status in ("queued", "processing"):
                queued_job = _queue_ingestion(version, settings)
                db.add(queued_job)
                requeued.append(version)
            elif version.status == "failed":
                # Preserve the failed state visible in the library while giving
                # the recovered source a fresh ingestion attempt.
                retry_job = _new_ingest_job(version, settings)
                db.add(retry_job)
                requeued.append(version)
        details["requeued_source_ids"] = [str(version.id) for version in requeued]

        db.add(
            AuditLog(
                actor=actor,
                action="source.restore",
                target_type="source",
                target_id=str(source.id),
                details=details,
            )
        )
        await db.commit()

        page_id: str | None = None
        try:
            page_id = await _republish_wiki_source_page(
                request,
                db,
                source.document_id,
                actor=actor,
            )
        except Exception:
            logger.exception(
                "republishing wiki source page failed",
                extra={"source_id": str(source.id), "document_id": str(source.document_id)},
            )
            await db.rollback()
            source = await _load_source(db, source_id)
            versions = await _load_document_versions(db, source.document_id)

        await _index_restored_sources(request, db, versions)
        if page_id is not None:
            await _index_restored_page(request, db, page_id)

    job = await _load_job(db, source)
    return source_dict(source, job=job)


def _source_not_trashed_error(source: Source) -> ApiError:
    return ApiError(
        "source.not_trashed",
        "Move this source to Trash before deleting it permanently.",
        status_code=409,
        details={"source_id": str(source.id), "document_id": str(source.document_id)},
    )


def _purge_blocked_error(source: Source, pages: list[WikiPage]) -> ApiError:
    return ApiError(
        "source.purge_blocked",
        (
            "This source is cited by other wiki pages. Remove those citations "
            "before deleting it permanently."
        ),
        status_code=409,
        details={
            "source_id": str(source.id),
            "document_id": str(source.document_id),
            "citing_pages": [
                {
                    "id": page.id,
                    "title": page.title,
                    "path": page.path,
                    "course": page.course,
                    "type": page.type,
                    "status": page.status,
                }
                for page in pages
            ],
        },
    )


async def _citing_wiki_pages(
    session: AsyncSession,
    document_id: uuid.UUID,
    version_ids: list[uuid.UUID],
) -> list[WikiPage]:
    if not version_ids:
        return []
    generated_page = and_(
        WikiPage.type == "source",
        WikiPage.frontmatter["source_document_id"].astext == str(document_id),
    )
    rows = await session.scalars(
        select(WikiPage)
        .join(WikiEvidence, WikiEvidence.page_id == WikiPage.id)
        .where(
            WikiEvidence.source_ref.in_([str(source_id) for source_id in version_ids]),
            not_(generated_page),
        )
        .distinct()
        .order_by(WikiPage.course, WikiPage.title, WikiPage.id)
    )
    return list(rows)


@dataclass(frozen=True)
class _PurgeBlob:
    sha256: str
    storage_path: str


def _document_blobs(versions: list[Source]) -> list[_PurgeBlob]:
    seen: set[str] = set()
    blobs: list[_PurgeBlob] = []
    for version in versions:
        if version.storage_path in seen:
            continue
        seen.add(version.storage_path)
        blobs.append(_PurgeBlob(sha256=version.sha256, storage_path=version.storage_path))
    return blobs


async def _shared_blob_paths(
    session: AsyncSession,
    blobs: list[_PurgeBlob],
    version_ids: list[uuid.UUID],
) -> set[str]:
    """Return blobs still referenced by another version or a pending duplicate."""

    if not blobs:
        return set()
    hashes = [blob.sha256 for blob in blobs]
    paths = [blob.storage_path for blob in blobs]
    remaining_sources = list(
        await session.scalars(
            select(Source).where(
                Source.id.not_in(version_ids),
                or_(Source.sha256.in_(hashes), Source.storage_path.in_(paths)),
            )
        )
    )
    pending_duplicates = list(
        await session.scalars(
            select(SourceBatchItem).where(
                SourceBatchItem.duplicate_decision.is_(None),
                SourceBatchItem.duplicate_source_id.is_not(None),
                SourceBatchItem.source_id.is_(None),
                SourceBatchItem.storage_path.is_not(None),
                or_(
                    SourceBatchItem.sha256.in_(hashes),
                    SourceBatchItem.storage_path.in_(paths),
                ),
            )
        )
    )
    shared: set[str] = set()
    for blob in blobs:
        if any(
            source.sha256 == blob.sha256 or source.storage_path == blob.storage_path
            for source in remaining_sources
        ) or any(
            item.sha256 == blob.sha256 or item.storage_path == blob.storage_path
            for item in pending_duplicates
        ):
            shared.add(blob.storage_path)
    return shared


async def _mark_purged_batch_items(
    session: AsyncSession,
    version_ids: list[uuid.UUID],
    now: datetime,
) -> list[str]:
    items = list(
        await session.scalars(
            select(SourceBatchItem).where(
                or_(
                    SourceBatchItem.source_id.in_(version_ids),
                    SourceBatchItem.duplicate_source_id.in_(version_ids),
                )
            )
        )
    )
    marked: list[str] = []
    for item in items:
        # Skipped duplicates already have a terminal state; keep it visible.
        if item.duplicate_decision == "skip":
            continue
        if item.error_code is not None:
            continue
        item.error_code = "source.purged"
        item.error_message = "The linked source was permanently deleted."
        item.error_details = {
            **(item.error_details or {}),
            "source_id": str(item.source_id) if item.source_id is not None else None,
            "duplicate_source_id": (
                str(item.duplicate_source_id) if item.duplicate_source_id is not None else None
            ),
        }
        item.updated_at = now
        marked.append(str(item.id))
    return marked


def _mark_citation_unavailable(citation: dict[str, Any], purged_ids: set[str]) -> bool:
    if str(citation.get("source_id") or "") not in purged_ids:
        return False
    changed = False
    for key, value in (
        ("resolved", False),
        ("citation_anchor", None),
        ("citation_url", None),
        ("source", None),
        ("source_page_id", None),
    ):
        if citation.get(key) != value:
            citation[key] = value
            changed = True
    issues = citation.get("issues")
    if not isinstance(issues, list):
        issues = []
        citation["issues"] = issues
        changed = True
    if not any(
        isinstance(issue, dict) and issue.get("code") == "evidence.source_not_found"
        for issue in issues
    ):
        issues.append(
            {
                "code": "evidence.source_not_found",
                "message": "The cited source was permanently deleted.",
                "details": {"source_id": str(citation.get("source_id"))},
            }
        )
        changed = True
    return changed


def _mark_citation_tree(value: Any, purged_ids: set[str]) -> bool:
    changed = False
    if isinstance(value, list):
        for item in value:
            changed = _mark_citation_tree(item, purged_ids) or changed
    elif isinstance(value, dict):
        if "source_id" in value and "resolved" in value:
            changed = _mark_citation_unavailable(value, purged_ids) or changed
        for item in value.values():
            changed = _mark_citation_tree(item, purged_ids) or changed
    return changed


async def _mark_purged_citations(
    session: AsyncSession,
    purged_ids: set[str],
) -> None:
    """Keep historical citations, but mark references to purged sources unavailable."""

    if not purged_ids:
        return
    for attempt in await session.scalars(select(QuizAttempt)):
        answers = attempt.answers
        if _mark_citation_tree(answers, purged_ids):
            attempt.answers = answers
            flag_modified(attempt, "answers")
    for item in await session.scalars(select(ReviewItem)):
        proposal = item.proposed_content
        if _mark_citation_tree(proposal, purged_ids):
            item.proposed_content = proposal
            flag_modified(item, "proposed_content")


@router.post("/{source_id}/purge")
async def purge_source(
    source_id: uuid.UUID,
    request: Request,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """Permanently delete every version and derived artifact of one source document."""

    actor = await actor_name(db, session)
    source = await _load_source(db, source_id)
    if source.trashed_at is None:
        raise _source_not_trashed_error(source)

    document_id = source.document_id
    versions = await _load_document_versions(db, document_id)
    version_ids = [version.id for version in versions]
    citing_pages = await _citing_wiki_pages(db, document_id, version_ids)
    if citing_pages:
        raise _purge_blocked_error(source, citing_pages)

    now = utcnow()
    blobs = _document_blobs(versions)
    shared_paths = await _shared_blob_paths(db, blobs, version_ids)
    page_count = int(
        await db.scalar(
            select(func.count())
            .select_from(SourcePage)
            .where(SourcePage.source_id.in_(version_ids))
        )
        or 0
    )
    chunk_count = int(
        await db.scalar(
            select(func.count()).select_from(Chunk).where(Chunk.source_id.in_(version_ids))
        )
        or 0
    )
    embedding_count = int(
        await db.scalar(
            select(func.count())
            .select_from(ChunkEmbedding)
            .join(Chunk, Chunk.id == ChunkEmbedding.chunk_id)
            .where(Chunk.source_id.in_(version_ids))
        )
        or 0
    )
    details: dict[str, Any] = {
        **_source_audit_details(source, versions),
        "versions_removed": len(versions),
        "pages_removed": page_count,
        "chunks_removed": chunk_count,
        "embeddings_removed": embedding_count,
        "stored_files": [
            {
                "sha256": blob.sha256,
                "path": blob.storage_path,
                "shared": blob.storage_path in shared_paths,
                "deleted": None,
            }
            for blob in blobs
        ],
    }

    # Delete the generated page first: its Git commit and index rebuild commit
    # the session, so it must run before the source rows are removed.
    wiki_page = None
    wiki_commit = None
    try:
        wiki_page, wiki_commit = await request.app.state.wiki.delete_source_page(
            db,
            source,
            actor=actor,
        )
    except Exception as exc:
        logger.exception(
            "deleting wiki source page failed",
            extra={"source_id": str(source_id), "document_id": str(document_id)},
        )
        await db.rollback()
        raise ApiError(
            "source.purge_failed",
            "The generated wiki page could not be deleted. Nothing was purged; try again.",
            status_code=500,
            details={"source_id": str(source_id), "document_id": str(document_id)},
        ) from exc

    details["wiki_page"] = (
        {
            "id": wiki_page.id,
            "path": wiki_page.path,
            "commit": wiki_commit,
            "status": "deleted",
        }
        if wiki_page is not None
        else None
    )
    details["batch_items_updated"] = await _mark_purged_batch_items(db, version_ids, now)
    await _mark_purged_citations(db, {str(value) for value in version_ids})
    await _cancel_ingest_jobs(db, versions, now)

    audit = AuditLog(
        actor=actor,
        action="source.purge",
        target_type="source",
        target_id=str(source_id),
        details=details,
    )
    db.add(audit)
    await db.execute(delete(Source).where(Source.id.in_(version_ids)))
    await db.commit()

    storage = _storage(request)
    stored_files: list[dict[str, Any]] = []
    for entry in details["stored_files"]:
        stored = dict(entry)
        if stored["shared"]:
            stored["deleted"] = False
            stored["reason"] = "shared"
        else:
            try:
                stored["deleted"] = storage.delete_blob(stored["path"])
                if not stored["deleted"]:
                    stored["reason"] = "missing"
            except Exception as exc:
                logger.exception(
                    "deleting source blob failed",
                    extra={"source_id": str(source_id), "path": stored["path"]},
                )
                stored["deleted"] = False
                stored["reason"] = "failed"
                stored["error"] = type(exc).__name__
        stored_files.append(stored)

    audit.details = {**details, "stored_files": stored_files}
    await db.commit()

    return {
        "source_id": str(source_id),
        "document_id": str(document_id),
        "versions_removed": len(versions),
        "pages_removed": page_count,
        "chunks_removed": chunk_count,
        "embeddings_removed": embedding_count,
        "wiki_page": details["wiki_page"],
        "batch_items_updated": details["batch_items_updated"],
        "stored_files": stored_files,
        "audit_id": audit.id,
    }
