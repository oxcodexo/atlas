"""Sensitivity boundary tests across ingestion, embeddings, search, and MCP."""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select

from atlas.db import Database
from atlas.embeddings import EmbeddingError, EmbeddingService
from atlas.llamaparse import LlamaParseClient, LlamaParseSensitivityError
from atlas.models import (
    AuditLog,
    Chunk,
    ChunkEmbedding,
    Source,
    SourcePage,
    WikiPage,
    utcnow,
)
from atlas.sensitivity import is_sensitive, may_leave_machine
from atlas.worker import Worker
from tests.conftest import FakeUpstream
from tests.fakes import FakeConverter
from tests.test_ingestion import FakeLlamaParse, low_quality_document, with_llamaparse_key
from tests.test_sources import authenticate, fixture_bytes, upload_source


def test_sensitivity_policy_allows_only_course_content_across_every_boundary() -> None:
    for sensitivity in ("course", "personal", "restricted"):
        expected = sensitivity == "course"
        assert may_leave_machine(sensitivity) is expected
        assert is_sensitive(sensitivity) is (not expected)
    assert is_sensitive("unknown-sensitivity") is True


async def seed_source(
    database: Database,
    *,
    sensitivity: str,
    text: str = "A private recursion note.",
) -> tuple[Source, SourcePage]:
    async with database.session() as session:
        source = Source(
            document_id=uuid.uuid4(),
            course="ada",
            kind="notes",
            sensitivity=sensitivity,
            title=f"{sensitivity.title()} source",
            filename=f"{sensitivity}.pdf",
            media_type="application/pdf",
            sha256=hashlib.sha256(f"{sensitivity}:{uuid.uuid4()}".encode()).hexdigest(),
            size_bytes=len(text),
            version=1,
            status="ready",
            storage_path="",
            page_count=1,
        )
        session.add(source)
        await session.flush()
        page = SourcePage(
            source_id=source.id,
            page_number=1,
            engine="docling",
            markdown=text,
            text=text,
            quality_score=1.0,
            quality_status="pass",
            language="en",
            blocks=[],
        )
        session.add(page)
        await session.flush()
        session.add(
            Chunk(
                source_id=source.id,
                source_page_id=page.id,
                page_number=1,
                chunk_index=0,
                text=text,
                content_hash=hashlib.sha256(text.encode()).hexdigest(),
                token_count=len(text.split()),
                bbox=[0.1, 0.1, 0.9, 0.2],
            )
        )
        await session.commit()
        return source, page


@pytest.mark.parametrize("sensitivity", ["personal", "restricted"])
async def test_embedding_a_sensitive_source_is_blocked_with_a_structured_error_and_audit(
    settings,
    database: Database,
    fake_upstream: FakeUpstream,
    sensitivity: str,
) -> None:
    source, _page = await seed_source(database, sensitivity=sensitivity)
    service = EmbeddingService(settings, http_transport=fake_upstream.transport)

    async with database.session() as session:
        with pytest.raises(EmbeddingError) as raised:
            await service.index_source(session, source.id)

    assert raised.value.code == "embedding.sensitivity_blocked"
    assert raised.value.params == {
        "source_id": str(source.id),
        "sensitivity": sensitivity,
        "boundary": "embedding",
    }
    assert fake_upstream.embedding_inputs == []

    async with database.session() as session:
        rows = list(
            await session.scalars(
                select(AuditLog).where(
                    AuditLog.action == "sensitivity.blocked",
                    AuditLog.target_id == str(source.id),
                )
            )
        )
    assert len(rows) == 1
    assert rows[0].target_type == "source"
    assert rows[0].details == {
        "boundary": "embedding",
        "sensitivity": sensitivity,
        "source_id": str(source.id),
    }


@pytest.mark.parametrize("sensitivity", ["personal", "restricted"])
async def test_embedding_a_sensitive_wiki_page_is_blocked_with_a_structured_error_and_audit(
    settings,
    database: Database,
    fake_upstream: FakeUpstream,
    sensitivity: str,
) -> None:
    page_id = f"ada.concept.private-{sensitivity}"
    async with database.session() as session:
        session.add(
            WikiPage(
                id=page_id,
                course="ada",
                type="concept",
                title="Private wiki page",
                origin="official",
                ai_generated=False,
                status="approved",
                path=f"ada/concepts/private-{sensitivity}.md",
                content_hash=hashlib.sha256(page_id.encode()).hexdigest(),
                body="PRIVATE-WIKI-PAGE-MARKER",
                frontmatter={"sensitivity": sensitivity},
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        await session.commit()

    service = EmbeddingService(settings, http_transport=fake_upstream.transport)
    async with database.session() as session:
        with pytest.raises(EmbeddingError) as raised:
            await service.index_page(session, page_id)

    assert raised.value.code == "embedding.sensitivity_blocked"
    assert raised.value.params == {
        "page_id": page_id,
        "sensitivity": sensitivity,
        "boundary": "embedding",
    }
    assert fake_upstream.embedding_inputs == []

    async with database.session() as session:
        rows = list(
            await session.scalars(
                select(AuditLog).where(
                    AuditLog.action == "sensitivity.blocked",
                    AuditLog.target_type == "wiki_page",
                    AuditLog.target_id == page_id,
                )
            )
        )
    assert len(rows) == 1
    assert rows[0].details == {
        "boundary": "embedding",
        "sensitivity": sensitivity,
        "page_id": page_id,
    }


@pytest.mark.parametrize("sensitivity", ["personal", "restricted"])
async def test_llamaparse_client_refuses_sensitive_content_before_any_request(
    settings,
    sensitivity: str,
) -> None:
    llama = FakeLlamaParse()
    client = LlamaParseClient(
        with_llamaparse_key(settings),
        transport=llama.transport,
    )
    with pytest.raises(LlamaParseSensitivityError, match=f"{sensitivity} content"):
        await client.parse_pages(
            Path("/tmp/private.pdf"),
            [1],
            sensitivity=sensitivity,
        )
    assert llama.requests == []


@pytest.mark.parametrize("sensitivity", ["personal", "restricted"])
async def test_drafting_never_sends_sensitive_evidence_to_cloud_chat(
    client,
    login,
    app,
    database: Database,
    fake_upstream: FakeUpstream,
    sensitivity: str,
) -> None:
    source, _page = await seed_source(
        database,
        sensitivity=sensitivity,
        text="A private recursion note.",
    )
    async with app.state.db.session() as session:
        loaded_source = await session.get(Source, source.id)
        loaded_page = await session.scalar(
            select(SourcePage).where(SourcePage.source_id == source.id)
        )
        assert loaded_source is not None
        assert loaded_page is not None
        await app.state.wiki.upsert_source_page(
            session,
            source=loaded_source,
            pages=[loaded_page],
        )

    headers = await authenticate(client, login)
    response = await client.post(
        "/api/wiki/concepts/draft",
        json={"course": "ada", "topic": "recursion"},
        headers=headers,
    )
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "drafting.evidence_unavailable"
    assert fake_upstream.drafting_requests == []
    assert fake_upstream.chat_requests == []


@pytest.mark.parametrize("sensitivity", ["personal", "restricted"])
async def test_ingestion_keeps_sensitive_documents_local_across_every_cloud_boundary(
    client,
    login,
    settings,
    database: Database,
    fake_upstream: FakeUpstream,
    sensitivity: str,
) -> None:
    marker = f"LOCAL-ONLY-{sensitivity.upper()}-MARKER"
    headers = await authenticate(client, login)
    created = (
        await upload_source(
            client,
            headers,
            filename="ada_sample.pdf",
            data=fixture_bytes("ada_sample.pdf") + f"\n% {marker}\n".encode(),
            title=f"{sensitivity.title()} source",
            sensitivity=sensitivity,
        )
    ).json()

    document = low_quality_document()
    document.pages[0].markdown = marker
    document.pages[0].text = marker
    document.pages[0].blocks[0].text = marker
    document.pages[0].blocks[0].markdown = marker
    llama = FakeLlamaParse()
    worker = Worker(
        settings,
        database,
        worker_id="sensitivity-test",
        converter=FakeConverter(document),
        llamaparse=LlamaParseClient(
            with_llamaparse_key(settings),
            transport=llama.transport,
        ),
        embedding=EmbeddingService(settings, http_transport=fake_upstream.transport),
    )
    assert await worker.run_once() is True

    # No cloud boundary received the content.
    assert llama.requests == []
    assert fake_upstream.embedding_inputs == []
    assert fake_upstream.chat_requests == []

    # The owner can still read the converted pages locally.
    detail = (await client.get(f"/api/sources/{created['id']}")).json()
    assert detail["status"] == "ready"
    pages = (await client.get(f"/api/sources/{created['id']}/pages")).json()["items"]
    assert pages[0]["text"] == marker

    async with database.session() as session:
        wiki_pages = list(await session.scalars(select(WikiPage)))
        embeddings = list(await session.scalars(select(ChunkEmbedding)))
    assert wiki_pages == []
    assert embeddings == []
