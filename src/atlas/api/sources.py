"""Source upload, versioning, page access, and archive endpoints."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from atlas.api.deps import get_current_session, get_db, require_session_csrf
from atlas.config import Settings
from atlas.errors import ApiError
from atlas.models import AuthSession, Job, Source, SourcePage, utcnow
from atlas.serialization import page_dict, source_dict
from atlas.storage import (
    SUPPORTED_MEDIA_TYPES,
    EmptyUpload,
    SourceStorage,
    UnsupportedFileType,
    UploadTooLarge,
    media_type_for,
    safe_filename,
)

Course = Literal["ada", "euler", "turing", "codd", "shannon", "berners"]
SourceKind = Literal["slides", "td", "exam", "external", "notes"]
Sensitivity = Literal["course", "personal", "restricted"]

router = APIRouter(prefix="/api/sources", tags=["sources"])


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
    return await session.scalar(select(Source).where(Source.sha256 == sha256))


def _duplicate(source: Source) -> ApiError:
    return ApiError(
        "source.duplicate",
        "This file has already been imported.",
        status_code=409,
        details={"existing_source_id": str(source.id)},
    )


@dataclass(frozen=True)
class _ReceivedUpload:
    filename: str
    media_type: str
    sha256: str
    size_bytes: int
    storage_path: str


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

    temp_path = storage.new_temp_path()
    try:
        sha256, size = storage.write_upload(
            file.file, temp_path, settings.ingestion_max_upload_bytes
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
    except Exception:
        storage.discard(temp_path)
        raise

    existing = await _find_by_hash(db, sha256)
    if existing is not None:
        storage.discard(temp_path)
        raise _duplicate(existing)

    try:
        storage_path = storage.commit(temp_path, sha256, filename)
    except Exception:
        storage.discard(temp_path)
        raise
    return _ReceivedUpload(
        filename=filename,
        media_type=media_type,
        sha256=sha256,
        size_bytes=size,
        storage_path=storage_path,
    )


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


def _queue_ingestion(source: Source, settings: Settings) -> Job:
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
    source.status = "queued"
    return job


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
    include_archived: bool = Query(default=False),
) -> dict[str, Any]:
    newer = aliased(Source)
    latest_version = (
        select(func.max(newer.version))
        .where(newer.document_id == Source.document_id)
        .correlate(Source)
        .scalar_subquery()
    )
    statement = select(Source).where(Source.version == latest_version)
    if not include_archived:
        statement = statement.where(Source.status != "archived")
    statement = statement.order_by(Source.created_at.desc())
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
    if source.status == "archived":
        raise ApiError(
            "source.archived",
            "An archived source cannot be reingested.",
            status_code=409,
            details={"source_id": str(source_id)},
        )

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


@router.post("/{source_id}/archive")
async def archive_source(
    source_id: uuid.UUID,
    session: Annotated[AuthSession, Depends(require_session_csrf)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    source = await _load_source(db, source_id)
    if source.status != "archived":
        source.status = "archived"
        source.archived_at = utcnow()
        await db.commit()
        await db.refresh(source)
    job = await _load_job(db, source)
    return source_dict(source, job=job)
