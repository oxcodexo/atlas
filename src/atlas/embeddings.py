"""Embedding gateway, content-hash cache, and the per-model vector index.

All embeddings go through 9Router. Vectors are cached by the SHA-256 of the
text they represent, so re-indexing unchanged content never calls the provider
again. Chunk and wiki-page vectors are stored per model, which lets a re-embed
job build a new index while search keeps using the previous one.

Sensitivity is enforced here as well: only ``course`` sources are embedded.
``personal`` and ``restricted`` content never leaves the machine.
"""

from __future__ import annotations

import hashlib
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any, Literal

import httpx
from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.config import Settings
from atlas.models import (
    Chunk,
    ChunkEmbedding,
    EmbeddingCache,
    Job,
    Source,
    SystemConfig,
    WikiPage,
    WikiPageEmbedding,
    utcnow,
)
from atlas.sensitivity import (
    COURSE_SENSITIVITY,
    SENSITIVE,
    audit_blocked,
    blocked_details,
    frontmatter_sensitivity,
    is_sensitive,
    may_leave_machine,
)
from atlas.usage import record_response_usage_safely

logger = logging.getLogger("atlas.embeddings")

EMBEDDING_JOB_KIND = "embedding.reembed"
ReembedMode = Literal["missing", "full"]


class EmbeddingError(Exception):
    """A stable, user-facing embedding failure. There is no silent fallback."""

    def __init__(
        self,
        code: str,
        message: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.params = params or {}


@dataclass(frozen=True)
class EmbeddingIndexState:
    active_model: str
    configured_model: str
    reembed_pending: bool


@dataclass(frozen=True)
class ReembedReport:
    model: str
    mode: ReembedMode
    chunks: int
    wiki_pages: int
    dimension: int | None


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def wiki_embedding_text(title: str, body: str, *, max_chars: int) -> str:
    text = f"{title}\n\n{body}".strip()
    return text[:max_chars]


class EmbeddingClient:
    """Minimal OpenAI-compatible embeddings client for 9Router."""

    def __init__(
        self,
        settings: Settings,
        *,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.http_transport = http_transport

    async def embed(
        self, texts: list[str], *, model: str
    ) -> tuple[list[list[float]], dict[str, Any], int]:
        if not texts:
            return [], {}, 0
        payload = {"model": model, "input": texts}
        headers: dict[str, str] = {}
        if self.settings.router_api_key is not None:
            headers["Authorization"] = f"Bearer {self.settings.router_api_key.get_secret_value()}"
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(
                timeout=self.settings.embedding_timeout_seconds,
                transport=self.http_transport,
            ) as client:
                response = await client.post(
                    f"{self.settings.router_url}/embeddings",
                    json=payload,
                    headers=headers,
                )
        except httpx.TimeoutException as exc:
            raise EmbeddingError(
                "embedding.router_timeout",
                "9Router did not answer the embeddings request within "
                f"{self.settings.embedding_timeout_seconds:g} s.",
                {"timeout_seconds": self.settings.embedding_timeout_seconds},
            ) from exc
        except httpx.HTTPError as exc:
            raise EmbeddingError(
                "embedding.router_unreachable",
                f"9Router is unreachable at {self.settings.router_url}.",
                {"router_url": self.settings.router_url},
            ) from exc

        if response.status_code in {401, 403}:
            raise EmbeddingError(
                "embedding.router_auth_failed",
                "9Router rejected the embeddings API key.",
                {"http_status": response.status_code},
            )
        if response.status_code >= 400:
            raise EmbeddingError(
                "embedding.request_failed",
                f"The embeddings call failed (HTTP {response.status_code}).",
                {"http_status": response.status_code},
            )

        try:
            body = response.json()
        except ValueError as exc:
            raise EmbeddingError(
                "embedding.invalid_response",
                "9Router returned a non-JSON embeddings response.",
            ) from exc
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, list) or len(data) != len(texts):
            raise EmbeddingError(
                "embedding.invalid_response",
                "9Router returned the wrong number of embedding vectors.",
                {"expected": len(texts)},
            )

        vectors: list[list[float]] = []
        for index, item in enumerate(data):
            if not isinstance(item, dict):
                raise EmbeddingError(
                    "embedding.invalid_response",
                    "9Router returned an invalid embedding item.",
                )
            if isinstance(item.get("index"), int) and item["index"] != index:
                raise EmbeddingError(
                    "embedding.invalid_response",
                    "9Router returned embedding vectors out of order.",
                )
            vector = item.get("embedding")
            if (
                not isinstance(vector, list)
                or not vector
                or not all(
                    isinstance(value, int | float) and not isinstance(value, bool)
                    for value in vector
                )
            ):
                raise EmbeddingError(
                    "embedding.invalid_response",
                    "9Router returned an empty or non-numeric embedding vector.",
                )
            vectors.append([float(value) for value in vector])
        return vectors, body, max(0, int((time.perf_counter() - started) * 1000))


class EmbeddingService:
    """Cache-aware embedding index shared by ingestion, wiki, and search."""

    def __init__(
        self,
        settings: Settings,
        *,
        http_transport: httpx.AsyncBaseTransport | None = None,
        client: EmbeddingClient | None = None,
    ) -> None:
        self.settings = settings
        self.client = client or EmbeddingClient(settings, http_transport=http_transport)

    @property
    def model(self) -> str:
        return self.settings.embedding_model

    # -- Pinned configuration ---------------------------------------------

    async def pinned(self, session: AsyncSession) -> tuple[str | None, int | None]:
        rows = list(
            await session.scalars(
                select(SystemConfig).where(
                    SystemConfig.key.in_(("embedding_model", "embedding_dimension"))
                )
            )
        )
        values = {row.key: row.value for row in rows}
        model = values.get("embedding_model")
        dimension = values.get("embedding_dimension")
        return (
            model if isinstance(model, str) and model else None,
            dimension if isinstance(dimension, int) and not isinstance(dimension, bool) else None,
        )

    async def active_model(self, session: AsyncSession) -> str:
        pinned_model, _ = await self.pinned(session)
        return pinned_model or self.settings.embedding_model

    async def active_dimension(self, session: AsyncSession) -> int | None:
        _, pinned_dimension = await self.pinned(session)
        return pinned_dimension or self.settings.embedding_dimension

    async def pin(self, session: AsyncSession, *, model: str, dimension: int | None) -> None:
        statement = (
            pg_insert(SystemConfig)
            .values(key="embedding_model", value=model)
            .on_conflict_do_update(
                index_elements=[SystemConfig.key],
                set_={"value": model, "updated_at": utcnow()},
            )
        )
        await session.execute(statement)
        if dimension is None:
            # A dimension without its model is stale. Clearing it lets the
            # next indexing pass measure the new model instead of comparing
            # against the previous model's dimension.
            await session.execute(
                delete(SystemConfig).where(SystemConfig.key == "embedding_dimension")
            )
        else:
            statement = (
                pg_insert(SystemConfig)
                .values(key="embedding_dimension", value=dimension)
                .on_conflict_do_update(
                    index_elements=[SystemConfig.key],
                    set_={"value": dimension, "updated_at": utcnow()},
                )
            )
            await session.execute(statement)
        await session.commit()

    # -- Cache-aware embedding --------------------------------------------

    async def embed_texts(
        self,
        session: AsyncSession,
        texts: list[str],
        *,
        model: str | None = None,
        expected_dimension: int | None = None,
        actor: str = "system",
    ) -> list[list[float]]:
        if not texts:
            return []
        target_model = model or self.model
        hashes = [content_hash(text) for text in texts]
        unique: dict[str, str] = {}
        for digest, text in zip(hashes, texts, strict=True):
            unique.setdefault(digest, text)

        cached = {
            row.content_hash: row
            for row in await session.scalars(
                select(EmbeddingCache).where(
                    EmbeddingCache.model == target_model,
                    EmbeddingCache.content_hash.in_(unique),
                )
            )
        }
        vectors: dict[str, list[float]] = {
            digest: [float(value) for value in row.embedding] for digest, row in cached.items()
        }
        dimensions = {row.dimension for row in cached.values()}
        if expected_dimension is not None:
            dimensions.add(expected_dimension)
        if len(dimensions) > 1:
            raise EmbeddingError(
                "embedding.dimension_mismatch",
                "Cached vectors for this embedding model have different dimensions.",
                {"dimensions": sorted(dimensions), "model": target_model},
            )
        known_dimension = next(iter(dimensions), None)

        missing = [(digest, text) for digest, text in unique.items() if digest not in vectors]
        for start in range(0, len(missing), self.settings.embedding_batch_size):
            batch = missing[start : start + self.settings.embedding_batch_size]
            batch_vectors, batch_body, latency_ms = await self.client.embed(
                [text for _, text in batch],
                model=target_model,
            )
            await record_response_usage_safely(
                session,
                body=batch_body,
                actor=actor,
                task="embedding.embed",
                fallback_model=target_model,
                latency_ms=latency_ms,
                details={"batch_size": len(batch)},
            )
            batch_dimension = _validate_vectors(batch_vectors)
            if known_dimension is not None and batch_dimension != known_dimension:
                raise EmbeddingError(
                    "embedding.dimension_mismatch",
                    "The embedding dimension changed for this model.",
                    {
                        "model": target_model,
                        "observed_dimension": batch_dimension,
                        "expected_dimension": known_dimension,
                    },
                )
            known_dimension = batch_dimension
            for (digest, _), vector in zip(batch, batch_vectors, strict=True):
                vectors[digest] = vector

        now = utcnow()
        for digest, vector in vectors.items():
            if digest in cached:
                continue
            session.add(
                EmbeddingCache(
                    content_hash=digest,
                    model=target_model,
                    embedding=vector,
                    dimension=len(vector),
                    created_at=now,
                )
            )
        if any(digest not in cached for digest in vectors):
            await session.commit()
        return [vectors[digest] for digest in hashes]

    # -- Index maintenance -------------------------------------------------

    async def index_chunks(
        self,
        session: AsyncSession,
        chunks: list[Chunk],
        *,
        model: str,
        only_missing: bool = False,
    ) -> int:
        if not chunks:
            return 0
        texts = [chunk.text for chunk in chunks]
        hashes = [content_hash(text) for text in texts]
        existing = {
            row.chunk_id: row
            for row in await session.scalars(
                select(ChunkEmbedding).where(
                    ChunkEmbedding.model == model,
                    ChunkEmbedding.chunk_id.in_([chunk.id for chunk in chunks]),
                )
            )
        }
        selected = [
            (chunk, text, digest)
            for chunk, text, digest in zip(chunks, texts, hashes, strict=True)
            if not only_missing
            or chunk.id not in existing
            or existing[chunk.id].content_hash != digest
        ]
        if not selected:
            return 0
        chunks = [chunk for chunk, _, _ in selected]
        texts = [text for _, text, _ in selected]
        hashes = [digest for _, _, digest in selected]

        vectors = await self.embed_texts(
            session,
            texts,
            model=model,
        )
        now = utcnow()
        for chunk, digest, vector in zip(chunks, hashes, vectors, strict=True):
            row = existing.get(chunk.id)
            if row is None:
                session.add(
                    ChunkEmbedding(
                        chunk_id=chunk.id,
                        model=model,
                        content_hash=digest,
                        embedding=vector,
                        dimension=len(vector),
                        created_at=now,
                    )
                )
            else:
                row.content_hash = digest
                row.embedding = vector
                row.dimension = len(vector)
                row.created_at = now
        await session.commit()
        return len(chunks)

    async def sync_wiki_pages(
        self,
        session: AsyncSession,
        pages: list[WikiPage],
        *,
        model: str,
        only_missing: bool = False,
    ) -> int:
        """Index approved pages and drop vectors for pages that lost approval."""
        approved: list[WikiPage] = []
        skipped: list[str] = []
        for page in pages:
            if page.status != "approved" or is_sensitive(frontmatter_sensitivity(page.frontmatter)):
                skipped.append(page.id)
            else:
                approved.append(page)
        if skipped:
            await session.execute(
                delete(WikiPageEmbedding).where(WikiPageEmbedding.page_id.in_(skipped))
            )
            await session.commit()
        if not approved:
            return 0
        texts = [
            wiki_embedding_text(
                page.title,
                page.body,
                max_chars=self.settings.embedding_max_chars,
            )
            for page in approved
        ]
        hashes = [content_hash(text) for text in texts]
        existing = {
            row.page_id: row
            for row in await session.scalars(
                select(WikiPageEmbedding).where(
                    WikiPageEmbedding.model == model,
                    WikiPageEmbedding.page_id.in_([page.id for page in approved]),
                )
            )
        }
        selected = [
            (page, text, digest)
            for page, text, digest in zip(approved, texts, hashes, strict=True)
            if not only_missing
            or page.id not in existing
            or existing[page.id].content_hash != digest
        ]
        if not selected:
            return 0
        approved = [page for page, _, _ in selected]
        texts = [text for _, text, _ in selected]
        hashes = [digest for _, _, digest in selected]

        vectors = await self.embed_texts(
            session,
            texts,
            model=model,
        )
        now = utcnow()
        for page, digest, vector in zip(approved, hashes, vectors, strict=True):
            row = existing.get(page.id)
            if row is None:
                session.add(
                    WikiPageEmbedding(
                        page_id=page.id,
                        model=model,
                        content_hash=digest,
                        embedding=vector,
                        dimension=len(vector),
                        created_at=now,
                    )
                )
            else:
                row.content_hash = digest
                row.embedding = vector
                row.dimension = len(vector)
                row.created_at = now
        await session.commit()
        return len(approved)

    async def index_source(
        self,
        session: AsyncSession,
        source_id: uuid.UUID,
        *,
        model: str | None = None,
    ) -> int:
        source = await session.get(Source, source_id)
        if source is None or source.trashed_at is not None or source.status != "ready":
            return 0
        if not may_leave_machine(source.sensitivity):
            await audit_blocked(
                session,
                actor="system",
                boundary="embedding",
                target_type="source",
                target_id=str(source.id),
                sensitivity=source.sensitivity,
                source_id=str(source.id),
            )
            raise EmbeddingError(
                "embedding.sensitivity_blocked",
                "Personal and restricted sources stay local and cannot be embedded.",
                blocked_details(
                    boundary="embedding",
                    sensitivity=source.sensitivity,
                    source_id=str(source.id),
                ),
            )
        chunks = list(
            await session.scalars(
                select(Chunk).where(Chunk.source_id == source_id).order_by(Chunk.id)
            )
        )
        return await self.index_chunks(
            session,
            chunks,
            model=model or await self.active_model(session),
        )

    async def index_page(
        self,
        session: AsyncSession,
        page_id: str,
        *,
        model: str | None = None,
    ) -> int:
        page = await session.get(WikiPage, page_id)
        if page is None:
            return 0
        declared_sensitivity = frontmatter_sensitivity(page.frontmatter)
        if is_sensitive(declared_sensitivity):
            await audit_blocked(
                session,
                actor="system",
                boundary="embedding",
                target_type="wiki_page",
                target_id=page.id,
                sensitivity=declared_sensitivity,
                page_id=page.id,
            )
            raise EmbeddingError(
                "embedding.sensitivity_blocked",
                "Personal and restricted wiki pages stay local and cannot be embedded.",
                blocked_details(
                    boundary="embedding",
                    sensitivity=declared_sensitivity,
                    page_id=page.id,
                ),
            )
        return await self.sync_wiki_pages(
            session,
            [page],
            model=model or await self.active_model(session),
        )

    # -- Re-embed jobs -----------------------------------------------------

    async def eligible_chunks(self, session: AsyncSession) -> list[Chunk]:
        return list(
            await session.scalars(
                select(Chunk)
                .join(Source, Source.id == Chunk.source_id)
                .where(
                    Source.sensitivity == COURSE_SENSITIVITY,
                    Source.status == "ready",
                    Source.trashed_at.is_(None),
                )
                .order_by(Chunk.id)
            )
        )

    async def eligible_wiki_pages(self, session: AsyncSession) -> list[WikiPage]:
        pages = list(
            await session.scalars(
                select(WikiPage).where(WikiPage.status == "approved").order_by(WikiPage.id)
            )
        )
        return [
            page for page in pages if not is_sensitive(frontmatter_sensitivity(page.frontmatter))
        ]

    async def purge_hidden_embeddings(self, session: AsyncSession) -> None:
        """Remove vectors that no longer belong to active, eligible content."""

        await session.execute(
            delete(ChunkEmbedding).where(
                ChunkEmbedding.chunk_id.in_(
                    select(Chunk.id)
                    .join(Source, Source.id == Chunk.source_id)
                    .where(Source.trashed_at.is_not(None))
                )
            )
        )
        await session.execute(
            delete(WikiPageEmbedding).where(
                WikiPageEmbedding.page_id.in_(
                    select(WikiPage.id).where(
                        or_(
                            WikiPage.status != "approved",
                            func.coalesce(
                                func.lower(WikiPage.frontmatter["sensitivity"].astext), ""
                            ).in_(SENSITIVE),
                        )
                    )
                )
            )
        )
        await session.commit()

    async def missing_counts(
        self,
        session: AsyncSession,
        *,
        model: str,
    ) -> tuple[int, int]:
        chunks = await self.eligible_chunks(session)
        chunk_rows = {
            row.chunk_id: row
            for row in await session.scalars(
                select(ChunkEmbedding).where(
                    ChunkEmbedding.model == model,
                    ChunkEmbedding.chunk_id.in_([chunk.id for chunk in chunks]),
                )
            )
        }
        pages = await self.eligible_wiki_pages(session)
        page_rows = {
            row.page_id: row
            for row in await session.scalars(
                select(WikiPageEmbedding).where(
                    WikiPageEmbedding.model == model,
                    WikiPageEmbedding.page_id.in_([page.id for page in pages]),
                )
            )
        }
        return (
            sum(
                1
                for chunk in chunks
                if chunk.id not in chunk_rows
                or chunk_rows[chunk.id].content_hash != content_hash(chunk.text)
            ),
            sum(
                1
                for page in pages
                if page.id not in page_rows
                or page_rows[page.id].content_hash
                != content_hash(
                    wiki_embedding_text(
                        page.title,
                        page.body,
                        max_chars=self.settings.embedding_max_chars,
                    )
                )
            ),
        )

    async def ensure_index(self, session: AsyncSession) -> EmbeddingIndexState:
        pinned_model, _ = await self.pinned(session)
        configured = self.settings.embedding_model
        active = pinned_model or configured
        missing_chunks, missing_pages = await self.missing_counts(session, model=active)

        reembed_job: Job | None = None
        if pinned_model is not None and pinned_model != configured:
            reembed_job = await self._enqueue(session, model=configured, mode="full")
        elif missing_chunks or missing_pages:
            await self._enqueue(session, model=active, mode="missing")

        return EmbeddingIndexState(
            active_model=active,
            configured_model=configured,
            reembed_pending=reembed_job is not None,
        )

    async def enqueue_missing(
        self,
        session: AsyncSession,
        *,
        model: str | None = None,
    ) -> Job | None:
        target = model or await self.active_model(session)
        missing_chunks, missing_pages = await self.missing_counts(session, model=target)
        if not missing_chunks and not missing_pages:
            return None
        return await self._enqueue(session, model=target, mode="missing")

    async def queue_missing_after_failure(self, session: AsyncSession) -> None:
        """Recover a failed indexing pass and queue a background backfill."""
        try:
            await session.rollback()
        except Exception:
            logger.exception("embedding session rollback failed")
        try:
            await self.enqueue_missing(session)
        except Exception:
            logger.exception("embedding backfill job could not be queued")

    async def _enqueue(
        self,
        session: AsyncSession,
        *,
        model: str,
        mode: ReembedMode,
    ) -> Job:
        active = list(
            await session.scalars(
                select(Job).where(
                    Job.kind == EMBEDDING_JOB_KIND,
                    Job.status.in_(("queued", "running")),
                )
            )
        )
        for job in active:
            payload = job.payload or {}
            if payload.get("model") == model and payload.get("mode", "missing") == mode:
                return job
        job = Job(
            id=uuid.uuid4(),
            kind=EMBEDDING_JOB_KIND,
            payload={"model": model, "mode": mode},
            status="queued",
            stage="queued",
        )
        session.add(job)
        await session.commit()
        return job

    async def reembed(
        self,
        session: AsyncSession,
        *,
        target_model: str,
        mode: ReembedMode = "missing",
    ) -> ReembedReport:
        await self.purge_hidden_embeddings(session)
        chunks = await self.eligible_chunks(session)
        chunk_count = await self.index_chunks(
            session,
            chunks,
            model=target_model,
            only_missing=mode == "missing",
        )
        pages = await self.eligible_wiki_pages(session)
        page_count = await self.sync_wiki_pages(
            session,
            pages,
            model=target_model,
            only_missing=mode == "missing",
        )
        dimension = await self._indexed_dimension(session, model=target_model)
        if target_model == self.settings.embedding_model:
            await self.pin(
                session,
                model=target_model,
                dimension=dimension or self.settings.embedding_dimension,
            )
        return ReembedReport(
            model=target_model,
            mode=mode,
            chunks=chunk_count,
            wiki_pages=page_count,
            dimension=dimension,
        )

    async def _indexed_dimension(self, session: AsyncSession, *, model: str) -> int | None:
        chunk_dimension = await session.scalar(
            select(ChunkEmbedding.dimension).where(ChunkEmbedding.model == model).limit(1)
        )
        if chunk_dimension is not None:
            return int(chunk_dimension)
        page_dimension = await session.scalar(
            select(WikiPageEmbedding.dimension).where(WikiPageEmbedding.model == model).limit(1)
        )
        return int(page_dimension) if page_dimension is not None else None

    async def count_indexed(self, session: AsyncSession, *, model: str) -> int:
        chunks = await session.scalar(
            select(func.count()).select_from(ChunkEmbedding).where(ChunkEmbedding.model == model)
        )
        pages = await session.scalar(
            select(func.count())
            .select_from(WikiPageEmbedding)
            .where(WikiPageEmbedding.model == model)
        )
        return int(chunks or 0) + int(pages or 0)


def _validate_vectors(vectors: list[list[float]]) -> int:
    if not vectors:
        raise EmbeddingError(
            "embedding.invalid_response",
            "9Router returned no embedding vectors.",
        )
    dimensions = {len(vector) for vector in vectors}
    if len(dimensions) != 1:
        raise EmbeddingError(
            "embedding.dimension_mismatch",
            "9Router returned vectors with different dimensions in one batch.",
            {"dimensions": sorted(dimensions)},
        )
    dimension = next(iter(dimensions))
    if dimension == 0:
        raise EmbeddingError(
            "embedding.invalid_response",
            "9Router returned empty embedding vectors.",
        )
    return dimension
