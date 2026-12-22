from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from atlas.conversion import ConvertedBlock, ConvertedDocument, ConvertedPage
from atlas.db import Database
from atlas.embeddings import EmbeddingService
from atlas.models import (
    Chunk,
    ChunkEmbedding,
    EmbeddingCache,
    Job,
    Source,
    SystemConfig,
    UsageEvent,
    WikiPageEmbedding,
)
from atlas.worker import Worker
from tests.conftest import FakeUpstream
from tests.fakes import FakeConverter
from tests.test_sources import authenticate, fixture_bytes, upload_source


def keyword_embedding(text: str) -> list[float]:
    """Deterministic three-dimensional vector keyed by course vocabulary."""

    folded = text.casefold()
    if "récurs" in folded or "recurs" in folded:
        return [1.0, 0.0, 0.0]
    if "boucle" in folded or "loop" in folded:
        return [0.0, 1.0, 0.0]
    return [0.0, 0.0, 1.0]


def page(text: str, *, page_number: int = 1) -> ConvertedPage:
    blocks = []
    if text.strip():
        blocks.append(
            ConvertedBlock(
                kind="text",
                text=text,
                markdown=text,
                bbox=[0.1, 0.2, 0.8, 0.4],
            )
        )
    return ConvertedPage(
        page_number=page_number,
        markdown=text,
        text=text,
        width=595.0,
        height=842.0,
        blocks=blocks,
    )


async def ingest(
    client,
    headers: dict[str, str],
    settings,
    database: Database,
    fake_upstream: FakeUpstream,
    *,
    title: str,
    text: str,
    filename: str = "ada_sample.pdf",
    sensitivity: str = "course",
) -> dict:
    created = (
        await upload_source(
            client,
            headers,
            filename=filename,
            data=fixture_bytes("ada_sample.pdf") + f"\n% {title}\n".encode(),
            title=title,
            course="ada",
            kind="slides",
            sensitivity=sensitivity,
        )
    ).json()
    worker = Worker(
        settings,
        database,
        worker_id="embedding-test",
        converter=FakeConverter(ConvertedDocument(pages=[page(text)])),
        embedding=EmbeddingService(settings, http_transport=fake_upstream.transport),
    )
    assert await worker.run_once() is True
    return created


async def test_embedding_cache_reuses_vectors_by_content_hash_and_model(
    settings, database: Database, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.embedding_fn = keyword_embedding
    service = EmbeddingService(settings, http_transport=fake_upstream.transport)

    async with database.session() as session:
        first = await service.embed_texts(session, ["récursivité"], model="model-a")
        second = await service.embed_texts(session, ["récursivité"], model="model-a")
        third = await service.embed_texts(session, ["récursivité"], model="model-b")

    assert first == [[1.0, 0.0, 0.0]]
    assert second == first
    assert third == first
    assert fake_upstream.embedding_inputs == [["récursivité"], ["récursivité"]]

    digest = hashlib.sha256("récursivité".encode()).hexdigest()
    async with database.session() as session:
        rows = list(await session.scalars(select(EmbeddingCache)))
    cached = {(row.content_hash, row.model): row for row in rows}
    assert set(cached) == {(digest, "model-a"), (digest, "model-b")}
    for row in cached.values():
        assert row.dimension == 3
        assert row.embedding == [1.0, 0.0, 0.0]
        assert row.created_at is not None


async def test_embedding_cache_deduplicates_repeated_text_in_one_batch(
    settings, database: Database, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.embedding_fn = keyword_embedding
    service = EmbeddingService(settings, http_transport=fake_upstream.transport)

    async with database.session() as session:
        vectors = await service.embed_texts(
            session,
            ["récursivité", "récursivité", "boucle"],
            model="model-a",
        )

    assert vectors == [[1.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]
    assert fake_upstream.embedding_inputs == [["récursivité", "boucle"]]


async def test_embedding_failure_is_reported_with_a_stable_code(
    settings, database: Database, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.embedding_status = 502
    service = EmbeddingService(settings, http_transport=fake_upstream.transport)

    async with database.session() as session:
        try:
            await service.embed_texts(session, ["recursion"], model="model-a")
        except Exception as exc:
            assert getattr(exc, "code", None) == "embedding.request_failed"
            assert "502" in str(exc)
        else:
            raise AssertionError("an embedding failure must not be swallowed")


async def test_embedding_dimension_is_validated_against_the_pinned_value(
    settings, database: Database, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.embedding_fn = keyword_embedding
    service = EmbeddingService(settings, http_transport=fake_upstream.transport)

    async with database.session() as session:
        await service.embed_texts(session, ["recursion"], model="model-a", expected_dimension=3)

    fake_upstream.embedding_fn = lambda _text: [1.0, 0.0]
    async with database.session() as session:
        try:
            await service.embed_texts(session, ["boucle"], model="model-a", expected_dimension=3)
        except Exception as exc:
            assert getattr(exc, "code", None) == "embedding.dimension_mismatch"
        else:
            raise AssertionError("a changed dimension must be rejected")


def test_embedding_service_reports_the_configured_model(settings) -> None:
    service = EmbeddingService(settings)
    assert service.model == settings.embedding_model


async def test_ingestion_embeds_course_chunks_with_model_and_dimension(
    client, login, settings, database: Database, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.embedding_fn = keyword_embedding
    headers = await authenticate(client, login)
    created = await ingest(
        client,
        headers,
        settings,
        database,
        fake_upstream,
        title="Récursivité",
        text="La récursivité est une technique fondamentale.",
    )

    async with database.session() as session:
        chunk_ids = set(
            await session.scalars(
                select(Chunk.id).where(Chunk.source_id == uuid.UUID(created["id"]))
            )
        )
        rows = list(
            await session.scalars(
                select(ChunkEmbedding).where(ChunkEmbedding.chunk_id.in_(chunk_ids))
            )
        )
    assert rows
    assert {row.model for row in rows} == {settings.embedding_model}
    assert {row.dimension for row in rows} == {3}
    assert all(row.embedding == [1.0, 0.0, 0.0] for row in rows)


async def test_ingestion_never_embeds_personal_or_restricted_content(
    client, login, settings, database: Database, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.embedding_fn = keyword_embedding
    headers = await authenticate(client, login)

    personal = await ingest(
        client,
        headers,
        settings,
        database,
        fake_upstream,
        title="Personal",
        text="La récursivité privée.",
        filename="ada_sample.pdf",
        sensitivity="personal",
    )
    restricted = await ingest(
        client,
        headers,
        settings,
        database,
        fake_upstream,
        title="Restricted",
        text="La récursivité restreinte.",
        filename="ada_td.docx",
        sensitivity="restricted",
    )

    async with database.session() as session:
        rows = list(await session.scalars(select(ChunkEmbedding)))
        cached = list(await session.scalars(select(EmbeddingCache)))
    assert rows == []
    assert cached == []
    assert fake_upstream.embedding_inputs == []

    async with database.session() as session:
        source_ids = set(
            await session.scalars(
                select(Chunk.source_id).where(
                    Chunk.source_id.in_([uuid.UUID(personal["id"]), uuid.UUID(restricted["id"])])
                )
            )
        )
    assert source_ids == {uuid.UUID(personal["id"]), uuid.UUID(restricted["id"])}


async def test_changing_the_embedding_model_starts_a_reembed_job_and_keeps_the_old_index(
    client, login, settings, database: Database, fake_upstream: FakeUpstream, monkeypatch
) -> None:
    fake_upstream.embedding_fn = keyword_embedding
    monkeypatch.setattr(settings, "embedding_model", "model-a")
    headers = await authenticate(client, login)
    await ingest(
        client,
        headers,
        settings,
        database,
        fake_upstream,
        title="Récursivité",
        text="La récursivité est une technique fondamentale.",
    )

    async with database.session() as session:
        service = EmbeddingService(settings, http_transport=fake_upstream.transport)
        await service.pin(session, model="model-a", dimension=3)

    monkeypatch.setattr(settings, "embedding_model", "model-b")
    async with database.session() as session:
        state = await EmbeddingService(
            settings, http_transport=fake_upstream.transport
        ).ensure_index(session)
        jobs = list(await session.scalars(select(Job).where(Job.kind == "embedding.reembed")))
    assert state.active_model == "model-a"
    assert state.configured_model == "model-b"
    assert state.reembed_pending is True
    assert len(jobs) == 1
    assert jobs[0].payload == {"model": "model-b", "mode": "full"}

    # The old model's vectors remain queryable while the new index is built.
    async with database.session() as session:
        old_rows = list(
            await session.scalars(select(ChunkEmbedding).where(ChunkEmbedding.model == "model-a"))
        )
        pinned_model = await session.scalar(
            select(SystemConfig.value).where(SystemConfig.key == "embedding_model")
        )
    assert old_rows
    assert pinned_model == "model-a"

    worker = Worker(
        settings,
        database,
        worker_id="embedding-test",
        converter=FakeConverter(ConvertedDocument(pages=[])),
        embedding=EmbeddingService(settings, http_transport=fake_upstream.transport),
    )
    assert await worker.run_once() is True

    async with database.session() as session:
        new_rows = list(
            await session.scalars(select(ChunkEmbedding).where(ChunkEmbedding.model == "model-b"))
        )
        still_old = list(
            await session.scalars(select(ChunkEmbedding).where(ChunkEmbedding.model == "model-a"))
        )
        pinned = {
            row.key: row.value
            for row in await session.scalars(
                select(SystemConfig).where(
                    SystemConfig.key.in_(("embedding_model", "embedding_dimension"))
                )
            )
        }
        job = await session.scalar(
            select(Job).where(Job.kind == "embedding.reembed").order_by(Job.created_at.desc())
        )
    assert new_rows
    assert still_old
    assert {row.model for row in new_rows} == {"model-b"}
    assert pinned == {"embedding_model": "model-b", "embedding_dimension": 3}
    assert job is not None and job.status == "succeeded"


async def test_embedding_failure_during_ingestion_keeps_the_source_usable(
    client, login, settings, database: Database, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.embedding_status = 502
    headers = await authenticate(client, login)
    created = await ingest(
        client,
        headers,
        settings,
        database,
        fake_upstream,
        title="Récursivité",
        text="La récursivité est une technique fondamentale.",
    )

    async with database.session() as session:
        chunks = list(
            await session.scalars(select(Chunk).where(Chunk.source_id == uuid.UUID(created["id"])))
        )
        embeddings = list(await session.scalars(select(ChunkEmbedding)))
        source = await session.get(Source, uuid.UUID(created["id"]))
        job = await session.scalar(
            select(Job).where(Job.kind == "embedding.reembed").order_by(Job.created_at.desc())
        )
    assert chunks
    assert embeddings == []
    assert source is not None and source.status == "ready"
    # A retry job is queued so the missing vectors can be backfilled later.
    assert job is not None and job.payload == {"model": settings.embedding_model, "mode": "missing"}


async def test_reindex_wiki_survives_an_embedding_failure(
    client, login, settings, database: Database, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.embedding_fn = keyword_embedding
    headers = await authenticate(client, login)
    response = await client.post(
        "/api/wiki/notes",
        json={
            "course": "ada",
            "title": "Récursivité",
            "body": "La récursivité s'appelle elle-même.",
            "tags": [],
            "concepts": [],
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    page_id = response.json()["page"]["id"]
    approved = await client.post(f"/api/wiki/pages/{page_id}/approve", headers=headers)
    assert approved.status_code == 200, approved.text

    async with database.session() as session:
        for row in list(await session.scalars(select(WikiPageEmbedding))):
            await session.delete(row)
        for row in list(await session.scalars(select(EmbeddingCache))):
            await session.delete(row)
        await session.commit()

    fake_upstream.embedding_status = 502
    reindex = await client.post("/api/wiki/reindex", headers=headers)
    assert reindex.status_code == 200, reindex.text

    async with database.session() as session:
        job = await session.scalar(
            select(Job).where(Job.kind == "embedding.reembed").order_by(Job.created_at.desc())
        )
    assert job is not None
    assert job.payload == {"model": settings.embedding_model, "mode": "missing"}


async def test_reembedding_an_empty_corpus_clears_the_old_pinned_dimension(
    settings, database: Database, fake_upstream: FakeUpstream, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "embedding_model", "model-a")
    async with database.session() as session:
        await EmbeddingService(settings, http_transport=fake_upstream.transport).pin(
            session, model="model-a", dimension=3
        )

    monkeypatch.setattr(settings, "embedding_model", "model-b")
    async with database.session() as session:
        state = await EmbeddingService(
            settings, http_transport=fake_upstream.transport
        ).ensure_index(session)
    assert state.reembed_pending is True

    worker = Worker(
        settings,
        database,
        worker_id="embedding-test",
        converter=FakeConverter(ConvertedDocument(pages=[])),
        embedding=EmbeddingService(settings, http_transport=fake_upstream.transport),
    )
    assert await worker.run_once() is True

    async with database.session() as session:
        values = {
            row.key: row.value
            for row in await session.scalars(
                select(SystemConfig).where(
                    SystemConfig.key.in_(("embedding_model", "embedding_dimension"))
                )
            )
        }
    assert values == {"embedding_model": "model-b"}


async def test_approved_wiki_pages_are_embedded_and_drafts_are_not(
    client, login, settings, database: Database, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.embedding_fn = keyword_embedding
    headers = await authenticate(client, login)

    draft = await client.post(
        "/api/wiki/notes",
        json={
            "course": "ada",
            "title": "Boucles",
            "body": "Une boucle répète une instruction.",
            "tags": [],
            "concepts": [],
        },
        headers=headers,
    )
    assert draft.status_code == 201, draft.text
    draft_id = draft.json()["page"]["id"]

    async with database.session() as session:
        rows = list(await session.scalars(select(WikiPageEmbedding)))
    assert rows == []

    approved = await client.post(f"/api/wiki/pages/{draft_id}/approve", headers=headers)
    assert approved.status_code == 200, approved.text

    async with database.session() as session:
        rows = list(await session.scalars(select(WikiPageEmbedding)))
    assert len(rows) == 1
    assert rows[0].page_id == draft_id
    assert rows[0].model == settings.embedding_model
    assert rows[0].dimension == 3
    assert rows[0].embedding == [0.0, 1.0, 0.0]


async def test_trash_purges_embeddings_and_restore_reindexes_source_and_wiki_page(
    client, login, settings, database: Database, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.embedding_fn = keyword_embedding
    headers = await authenticate(client, login)
    created = await ingest(
        client,
        headers,
        settings,
        database,
        fake_upstream,
        title="Récursivité",
        text="La récursivité est une technique fondamentale.",
    )

    async with database.session() as session:
        chunk_ids = set(
            await session.scalars(
                select(Chunk.id).where(Chunk.source_id == uuid.UUID(created["id"]))
            )
        )
        chunk_rows = list(
            await session.scalars(
                select(ChunkEmbedding).where(ChunkEmbedding.chunk_id.in_(chunk_ids))
            )
        )
        page_rows = list(await session.scalars(select(WikiPageEmbedding)))
    assert chunk_rows
    assert len(page_rows) == 1
    page_id = page_rows[0].page_id

    search = await client.get("/api/search", params={"q": "récursivité"})
    assert search.status_code == 200, search.text
    assert {item["result_type"] for item in search.json()["items"]} == {"source", "wiki"}

    trashed = await client.post(f"/api/sources/{created['id']}/trash", headers=headers)
    assert trashed.status_code == 200, trashed.text
    async with database.session() as session:
        assert list(await session.scalars(select(ChunkEmbedding))) == []
        assert list(await session.scalars(select(WikiPageEmbedding))) == []

    hidden_search = await client.get("/api/search", params={"q": "récursivité"})
    assert hidden_search.status_code == 200
    assert hidden_search.json()["items"] == []

    restored = await client.post(f"/api/sources/{created['id']}/restore", headers=headers)
    assert restored.status_code == 200, restored.text
    async with database.session() as session:
        restored_chunks = list(await session.scalars(select(ChunkEmbedding)))
        restored_pages = list(await session.scalars(select(WikiPageEmbedding)))
    assert restored_chunks
    assert {row.model for row in restored_chunks} == {settings.embedding_model}
    assert len(restored_pages) == 1
    assert restored_pages[0].page_id == page_id
    assert restored_pages[0].embedding == [1.0, 0.0, 0.0]

    restored_search = await client.get("/api/search", params={"q": "récursivité"})
    assert restored_search.status_code == 200
    assert {item["result_type"] for item in restored_search.json()["items"]} == {
        "source",
        "wiki",
    }


async def test_wiki_reindex_purges_migrated_trash_embeddings(
    client, login, settings, database: Database, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.embedding_fn = keyword_embedding
    headers = await authenticate(client, login)
    created = await ingest(
        client,
        headers,
        settings,
        database,
        fake_upstream,
        title="Récursivité",
        text="La récursivité est une technique fondamentale.",
    )

    async with database.session() as session:
        source = await session.get(Source, uuid.UUID(created["id"]))
        assert source is not None
        source.trashed_at = datetime.now(UTC)
        await session.commit()

    async with database.session() as session:
        assert list(await session.scalars(select(ChunkEmbedding)))
        assert list(await session.scalars(select(WikiPageEmbedding)))

    reindex = await client.post("/api/wiki/reindex", headers=headers)
    assert reindex.status_code == 200, reindex.text
    async with database.session() as session:
        assert list(await session.scalars(select(ChunkEmbedding))) == []
        assert list(await session.scalars(select(WikiPageEmbedding))) == []


async def test_embedding_usage_is_recorded_when_the_router_reports_it(
    settings, database: Database, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.embedding_usage = {"prompt_tokens": 12, "total_tokens": 12, "cost": 0.000004}
    service = EmbeddingService(settings, http_transport=fake_upstream.transport)

    async with database.session() as session:
        await service.embed_texts(session, ["récursivité"], model="model-a", actor="alice")
        await session.commit()

    async with database.session() as session:
        event = await session.scalar(select(UsageEvent))

    assert event is not None
    assert event.actor == "alice"
    assert event.task == "embedding.embed"
    assert event.model == fake_upstream.embedding_response_model
    assert event.prompt_tokens == 12
    assert event.total_tokens == 12
    assert float(event.estimated_cost_usd or 0) == 0.000004
