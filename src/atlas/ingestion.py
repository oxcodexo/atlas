"""Durable source ingestion from stored file to page-level text."""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import delete, update

from atlas.chunking import chunk_page
from atlas.config import Settings
from atlas.conversion import ConvertedDocument, ConvertedPage, DoclingConverter
from atlas.db import Database
from atlas.embeddings import EmbeddingService
from atlas.llamaparse import FallbackPage, LlamaParseClient
from atlas.models import Chunk, Job, Source, SourcePage, utcnow
from atlas.quality import assess_page
from atlas.runtime_settings import IngestionRuntimeSettings
from atlas.sensitivity import may_leave_machine
from atlas.storage import SourceStorage
from atlas.wiki import WikiService

logger = logging.getLogger("atlas.ingestion")


class IngestionError(Exception):
    pass


@dataclass
class _ProgressState:
    percent: int = 10
    stage: str = "converting"
    revision: int = 0


class IngestionService:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        *,
        converter: DoclingConverter | None = None,
        llamaparse: LlamaParseClient | None = None,
        storage: SourceStorage | None = None,
        runtime_settings: IngestionRuntimeSettings | None = None,
        wiki: WikiService | None = None,
        embedding: EmbeddingService | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.converter = converter or DoclingConverter(settings)
        self.llamaparse = llamaparse or LlamaParseClient(settings)
        self.storage = storage or SourceStorage(settings.source_dir)
        self.runtime_settings = runtime_settings or IngestionRuntimeSettings.from_settings(settings)
        self.wiki = wiki or WikiService(settings)
        self.embedding = embedding

    async def process(self, job: Job) -> None:
        source_id = self._source_id(job)
        await self._set_job(job.id, 5, "preparing")
        source = await self._load_source(source_id)
        if source is None:
            raise IngestionError("The source attached to this job could not be found.")
        if source.trashed_at is not None:
            await self._set_job(job.id, 100, "cancelled")
            return

        await self._mark_processing(source_id)
        path = self.storage.path_for(source.storage_path)
        try:
            document = await self._convert_with_progress(job, path)
            if not document.pages:
                raise IngestionError("Docling did not extract any page from the document.")
            self._assess(document)
            await self._apply_fallback(job, source, document)
            await self._set_job(job.id, 90, "saving_pages")
            await self._persist(source, document)
            await self._set_job(job.id, 93, "embedding")
            await self._embed_source(source_id)
            await self._set_job(job.id, 95, "publishing_wiki")
            await self._publish_source_page(source_id)
        except Exception:
            await self._mark_failed(source_id)
            raise
        await self._set_job(job.id, 100, "done")

    @staticmethod
    def _source_id(job: Job) -> uuid.UUID:
        raw = (job.payload or {}).get("source_id")
        try:
            return uuid.UUID(str(raw))
        except (TypeError, ValueError) as exc:
            raise IngestionError("The ingestion job has no source identifier.") from exc

    async def _load_source(self, source_id: uuid.UUID) -> Source | None:
        async with self.db.session() as session:
            return await session.get(Source, source_id)

    async def _mark_processing(self, source_id: uuid.UUID) -> None:
        async with self.db.session() as session:
            source = await session.get(Source, source_id)
            if source is not None and source.trashed_at is None:
                source.status = "processing"
                await session.commit()

    async def _mark_failed(self, source_id: uuid.UUID) -> None:
        async with self.db.session() as session:
            source = await session.get(Source, source_id)
            if source is not None and source.trashed_at is None:
                source.status = "failed"
                await session.commit()

    async def _convert_with_progress(self, job: Job, path: Path) -> ConvertedDocument:
        loop = asyncio.get_running_loop()
        state = _ProgressState()
        await self._set_job(job.id, state.percent, state.stage)

        def report(percent: int, stage: str) -> None:
            loop.call_soon_threadsafe(_update_state, state, percent, stage)

        task = asyncio.create_task(self.converter.convert(path, report))
        flushed = state.revision
        while True:
            done, _ = await asyncio.wait({task}, timeout=0.5)
            if state.revision != flushed:
                flushed = state.revision
                await self._set_job(job.id, state.percent, state.stage)
            if task in done:
                break
        document = await task
        await self._set_job(job.id, 65, "converting")
        return document

    def _assess(self, document: ConvertedDocument) -> None:
        for page in document.pages:
            self._assess_page(page)

    def _assess_page(self, page: ConvertedPage) -> None:
        score, status, language = assess_page(
            page.text,
            min_chars=self.settings.ingestion_min_page_chars,
            threshold=self.runtime_settings.quality_threshold,
            scan_confidence=page.scan_confidence,
        )
        page.quality_score = score
        page.quality_status = status
        page.language = language

    async def _apply_fallback(self, job: Job, source: Source, document: ConvertedDocument) -> None:
        failed = [page.page_number for page in document.pages if page.quality_status == "failed"]
        if (
            not failed
            or not may_leave_machine(source.sensitivity)
            or not self.runtime_settings.llamaparse_fallback_enabled
            or not self.llamaparse.configured
        ):
            return
        await self._set_job(job.id, 70, "fallback")
        try:
            recovered = await self.llamaparse.parse_pages(
                self.storage.path_for(source.storage_path),
                failed,
                filename=source.filename,
                media_type=source.media_type,
                sensitivity=source.sensitivity,
            )
        except Exception:
            logger.exception("llamaparse fallback failed", extra={"source_id": str(source.id)})
            raise
        pages = {page.page_number: page for page in document.pages}
        for page_number, fallback in recovered.items():
            page = pages.get(page_number)
            if page is None:
                continue
            self._replace_with_fallback(page, fallback)

    def _replace_with_fallback(self, page: ConvertedPage, fallback: FallbackPage) -> None:
        page.apply_fallback(markdown=fallback.markdown, text=fallback.text)
        self._assess_page(page)

    async def _persist(self, source: Source, document: ConvertedDocument) -> None:
        async with self.db.session() as session:
            stored = await session.get(Source, source.id)
            if stored is None:
                raise IngestionError("The source disappeared during ingestion.")
            if stored.trashed_at is not None:
                return
            await session.execute(delete(Chunk).where(Chunk.source_id == source.id))
            await session.execute(delete(SourcePage).where(SourcePage.source_id == source.id))
            stored_pages: list[tuple[SourcePage, ConvertedPage]] = []
            for page in document.pages:
                stored_page = SourcePage(
                    source_id=source.id,
                    page_number=page.page_number,
                    engine=page.engine,
                    markdown=page.markdown,
                    text=page.text,
                    quality_score=page.quality_score,
                    quality_status=page.quality_status,
                    language=page.language,
                    width=page.width,
                    height=page.height,
                    blocks=[
                        {
                            "kind": block.kind,
                            "text": block.text,
                            "markdown": block.markdown,
                            "bbox": block.bbox,
                        }
                        for block in page.blocks
                    ],
                )
                session.add(stored_page)
                stored_pages.append((stored_page, page))
            await session.flush()
            for stored_page, page in stored_pages:
                for chunk_index, chunk in enumerate(chunk_page(page)):
                    session.add(
                        Chunk(
                            source_id=source.id,
                            source_page_id=stored_page.id,
                            page_number=page.page_number,
                            chunk_index=chunk_index,
                            text=chunk.text,
                            content_hash=chunk.content_hash,
                            token_count=chunk.token_count,
                            bbox=chunk.bbox,
                        )
                    )
            stored.page_count = len(document.pages)
            if stored.status != "superseded":
                stored.status = "ready"
                await session.execute(
                    update(Source)
                    .where(
                        Source.document_id == stored.document_id,
                        Source.version < stored.version,
                        Source.trashed_at.is_(None),
                        Source.status != "superseded",
                    )
                    .values(status="superseded", updated_at=utcnow())
                )
            await session.commit()

    async def _embed_source(self, source_id: uuid.UUID) -> None:
        if self.embedding is None:
            return
        try:
            async with self.db.session() as session:
                source = await session.get(Source, source_id)
                if (
                    source is None
                    or source.trashed_at is not None
                    or not may_leave_machine(source.sensitivity)
                ):
                    return
                try:
                    await self.embedding.index_source(session, source_id)
                except Exception:
                    # Embeddings are an enhancement. The source stays usable
                    # through full-text search and a background job backfills
                    # the vectors.
                    logger.exception(
                        "source embedding failed",
                        extra={"source_id": str(source_id)},
                    )
                    await self.embedding.queue_missing_after_failure(session)
        except Exception:
            logger.exception(
                "source embedding session failed",
                extra={"source_id": str(source_id)},
            )

    async def _publish_source_page(self, source_id: uuid.UUID) -> None:
        # Wiki publication needs Git and the wiki directory. A failure there must
        # not turn a successfully converted source into a failed one; the next
        # startup backfills any missing source page.
        try:
            async with self.db.session() as session:
                source = await session.get(Source, source_id)
                if (
                    source is None
                    or source.trashed_at is not None
                    or not may_leave_machine(source.sensitivity)
                ):
                    return
                page = await self.wiki.publish_source(session, source_id)
                if page is not None and self.embedding is not None:
                    try:
                        await self.embedding.index_page(session, page.id)
                    except Exception:
                        logger.exception(
                            "source page embedding failed",
                            extra={"source_id": str(source_id), "page_id": page.id},
                        )
                        await self.embedding.queue_missing_after_failure(session)
        except Exception:
            logger.exception(
                "source page publication failed",
                extra={"source_id": str(source_id)},
            )

    async def _set_job(self, job_id: uuid.UUID, progress: int, stage: str) -> None:
        async with self.db.session() as session:
            job = await session.get(Job, job_id)
            if job is None or job.status == "cancelled":
                return
            job.progress = max(0, min(100, progress))
            job.stage = stage
            await session.commit()


def _update_state(state: _ProgressState, percent: int, stage: str) -> None:
    state.percent = percent
    state.stage = stage
    state.revision += 1
