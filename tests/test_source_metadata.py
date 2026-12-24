"""Source metadata editing, sensitivity guard, and derived sync."""

from __future__ import annotations

import json
import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from atlas.conversion import ConvertedBlock, ConvertedDocument, ConvertedPage
from atlas.db import Database
from atlas.embeddings import EmbeddingService
from atlas.models import (
    AuditLog,
    Chunk,
    ChunkEmbedding,
    Job,
    Source,
    WikiLink,
    WikiPage,
    WikiPageEmbedding,
)
from atlas.wiki import WikiService
from atlas.worker import Worker
from tests.conftest import FakeUpstream
from tests.fakes import FakeConverter
from tests.test_mcp import issue_token, mcp_session
from tests.test_source_pages import read_page
from tests.test_sources import authenticate, fixture_bytes, upload_source

TEXT = "Une fonction récursive s'appelle elle-même jusqu'au cas de base."


def document(text: str = TEXT) -> ConvertedDocument:
    return ConvertedDocument(
        pages=[
            ConvertedPage(
                page_number=1,
                markdown=f"# Structures\n\n{text}",
                text=f"Structures\n{text}",
                width=595.0,
                height=842.0,
                blocks=[
                    ConvertedBlock(
                        kind="text",
                        text=text,
                        markdown=text,
                        bbox=[0.1, 0.2, 0.8, 0.3],
                    )
                ],
            )
        ]
    )


async def ingest(
    settings,
    database: Database,
    *,
    text: str = TEXT,
    embedding: EmbeddingService | None = None,
) -> None:
    worker = Worker(
        settings,
        database,
        worker_id="metadata-test",
        converter=FakeConverter(document(text)),
        embedding=embedding,
    )
    assert await worker.run_once() is True


async def upload_ingested(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    settings,
    database: Database,
    *,
    title: str,
    marker: str,
    course: str = "ada",
    kind: str = "slides",
    sensitivity: str = "course",
    embedding: EmbeddingService | None = None,
) -> dict[str, Any]:
    response = await upload_source(
        client,
        headers,
        data=fixture_bytes("ada_sample.pdf") + f"\n% {marker}\n".encode(),
        title=title,
        course=course,
        kind=kind,
        sensitivity=sensitivity,
    )
    assert response.status_code == 201, response.text
    created = response.json()
    await ingest(settings, database, embedding=embedding)
    return created


async def source_wiki_pages(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    *,
    course: str = "ada",
) -> list[dict[str, Any]]:
    response = await client.get(
        "/api/wiki/pages",
        params={"type": "source", "course": course},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()["items"]


async def metadata_audits(
    client: httpx.AsyncClient, headers: dict[str, str]
) -> list[dict[str, Any]]:
    response = await client.get(
        "/api/system/audit",
        params={"action": "source.metadata_update"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()["items"]


async def test_metadata_patch_requires_session_csrf_and_active_source(
    app,
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    created = await upload_ingested(
        client,
        headers,
        settings,
        database,
        title="Editable source",
        marker="metadata-guard",
    )
    url = f"/api/sources/{created['id']}"

    missing_csrf = await client.patch(url, json={"title": "No token"})
    assert missing_csrf.status_code == 403
    assert missing_csrf.json()["error"]["code"] == "auth.csrf_invalid"

    wrong_csrf = await client.patch(
        url,
        json={"title": "Wrong token"},
        headers={"X-CSRF-Token": f"{headers['X-CSRF-Token']}-wrong"},
    )
    assert wrong_csrf.status_code == 403
    assert wrong_csrf.json()["error"]["code"] == "auth.csrf_invalid"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as anonymous:
        anonymous_token = (await anonymous.get("/api/auth/csrf")).json()["csrf_token"]
        unauthenticated = await anonymous.patch(
            url,
            json={"title": "Anonymous"},
            headers={"X-CSRF-Token": anonymous_token},
        )
        assert unauthenticated.status_code == 401
        assert unauthenticated.json()["error"]["code"] == "auth.unauthenticated"

    missing = await client.patch(
        f"/api/sources/{uuid.uuid4()}",
        json={"title": "Missing"},
        headers=headers,
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "source.not_found"

    await client.post(f"{url}/trash", headers=headers)
    trashed = await client.patch(url, json={"title": "Hidden"}, headers=headers)
    assert trashed.status_code == 409
    assert trashed.json()["error"]["code"] == "source.trashed"
    assert await metadata_audits(client, headers) == []


@pytest.mark.parametrize(
    ("payload", "code"),
    [
        ({}, "source.invalid_metadata"),
        ({"sensitivity_acknowledged": True}, "source.invalid_metadata"),
        ({"title": None}, "source.invalid_title"),
        ({"title": 12}, "source.invalid_title"),
        ({"title": "   "}, "source.invalid_title"),
        ({"title": "x" * 301}, "source.invalid_title"),
        ({"course": None}, "source.invalid_course"),
        ({"course": 12}, "source.invalid_course"),
        ({"course": "biology"}, "source.invalid_course"),
        ({"kind": None}, "source.invalid_kind"),
        ({"kind": "flashcards"}, "source.invalid_kind"),
        ({"sensitivity": None}, "source.invalid_sensitivity"),
        ({"sensitivity": "public"}, "source.invalid_sensitivity"),
    ],
)
async def test_metadata_patch_validates_fields_clearly(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
    payload: dict[str, Any],
    code: str,
) -> None:
    headers = await authenticate(client, login)
    created = await upload_ingested(
        client,
        headers,
        settings,
        database,
        title="Validation source",
        marker=f"metadata-validation-{code}-{len(payload)}",
    )
    response = await client.patch(f"/api/sources/{created['id']}", json=payload, headers=headers)
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == code
    if code != "source.invalid_metadata":
        assert error["details"]["field"] in {
            "title",
            "course",
            "kind",
            "sensitivity",
        }

    detail = await client.get(f"/api/sources/{created['id']}", headers=headers)
    assert detail.json()["title"] == "Validation source"
    assert detail.json()["course"] == "ada"
    assert detail.json()["kind"] == "slides"
    assert detail.json()["sensitivity"] == "course"


async def test_metadata_patch_openapi_documents_enums_and_limits(
    client: httpx.AsyncClient,
) -> None:
    response = await client.get("/openapi.json")
    assert response.status_code == 200
    properties = response.json()["components"]["schemas"]["SourceMetadataUpdateRequest"][
        "properties"
    ]
    assert properties["title"]["type"] == "string"
    assert properties["title"]["maxLength"] == 300
    assert properties["course"]["type"] == "string"
    assert properties["course"]["enum"] == [
        "ada",
        "euler",
        "turing",
        "codd",
        "shannon",
        "berners",
    ]
    assert properties["kind"]["enum"] == ["slides", "td", "exam", "external", "notes"]
    assert properties["sensitivity"]["enum"] == ["course", "personal", "restricted"]


async def test_metadata_patch_rejects_unknown_fields_and_non_boolean_ack(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    created = await upload_ingested(
        client,
        headers,
        settings,
        database,
        title="Strict payload source",
        marker="metadata-strict-payload",
    )
    for payload in (
        {"course": "euler", "unknown": True},
        {"title": "Valid", "unknown": True},
        {"sensitivity": "personal", "sensitivity_acknowledged": "yes"},
        {"sensitivity": "personal", "sensitivity_acknowledged": 1},
    ):
        response = await client.patch(
            f"/api/sources/{created['id']}", json=payload, headers=headers
        )
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "validation_error"


async def test_title_and_kind_edits_refresh_wiki_page_and_preserve_artifact_and_versions(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    first = await upload_ingested(
        client,
        headers,
        settings,
        database,
        title="Original title",
        marker="metadata-title-kind",
    )
    first_bytes = fixture_bytes("ada_sample.pdf") + b"\n% metadata-title-kind\n"
    page = (await source_wiki_pages(client, headers))[0]
    page_path = settings.wiki_dir / page["path"]
    original_frontmatter, _ = read_page(page_path)
    original_history = (
        await client.get(f"/api/wiki/pages/{page['id']}/history", headers=headers)
    ).json()["items"]
    original_evidence = (
        await client.get(f"/api/wiki/pages/{page['id']}/evidence", headers=headers)
    ).json()["items"]

    updated = await client.patch(
        f"/api/sources/{first['id']}",
        json={"title": "  Structures corrigées  ", "kind": "td"},
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["title"] == "Structures corrigées"
    assert body["kind"] == "td"
    assert body["sensitivity"] == "course"
    assert body["id"] == first["id"]
    assert body["document_id"] == first["document_id"]
    assert body["filename"] == first["filename"]
    assert body["media_type"] == first["media_type"]
    assert body["format"] == first["format"] == "pdf"
    assert body["sha256"] == first["sha256"]
    assert body["size_bytes"] == first["size_bytes"]
    assert body["version"] == first["version"] == 1
    assert body["trashed_at"] is None

    async with database.session() as session:
        source = await session.get(Source, uuid.UUID(first["id"]))
        assert source is not None
        stored_bytes = (settings.source_dir / source.storage_path).read_bytes()
    assert stored_bytes == first_bytes

    pages = await source_wiki_pages(client, headers)
    assert len(pages) == 1
    assert pages[0]["id"] == page["id"]
    assert pages[0]["path"] == page["path"]
    assert pages[0]["title"] == "Structures corrigées"
    assert pages[0]["status"] == "approved"
    assert pages[0]["origin"] == "official"

    frontmatter, markdown = read_page(page_path)
    assert frontmatter["id"] == page["id"]
    assert frontmatter["title"] == "Structures corrigées"
    assert frontmatter["source_kind"] == "td"
    assert frontmatter["sensitivity"] == "course"
    assert "td" in frontmatter["tags"]
    assert frontmatter["sources"] == original_frontmatter["sources"]
    assert "# Structures corrigées" in markdown
    assert "Une fonction récursive" in markdown

    evidence = (await client.get(f"/api/wiki/pages/{page['id']}/evidence", headers=headers)).json()[
        "items"
    ]
    assert len(evidence) == len(original_evidence)
    assert evidence[0]["source_id"] == first["id"]
    assert evidence[0]["quote"] == original_evidence[0]["quote"]

    history = (await client.get(f"/api/wiki/pages/{page['id']}/history", headers=headers)).json()[
        "items"
    ]
    assert len(history) == len(original_history) + 1
    assert history[0]["action"] == "update"

    audits = await metadata_audits(client, headers)
    assert len(audits) == 1
    audit = audits[0]
    assert audit["actor"] == "student"
    assert audit["target_type"] == "source"
    assert audit["target_id"] == first["id"]
    assert audit["details"]["before"] == {
        "title": "Original title",
        "course": "ada",
        "kind": "slides",
        "sensitivity": "course",
    }
    assert audit["details"]["after"] == {
        "title": "Structures corrigées",
        "course": "ada",
        "kind": "td",
        "sensitivity": "course",
    }
    assert audit["details"]["changed_fields"] == ["title", "kind"]
    assert audit["details"]["document_id"] == first["document_id"]

    # Repeating the same values is a no-op and adds no audit row.
    repeated = await client.patch(
        f"/api/sources/{first['id']}",
        json={"title": "Structures corrigées", "kind": "td"},
        headers=headers,
    )
    assert repeated.status_code == 200
    assert len(await metadata_audits(client, headers)) == 1

    # A replacement version carries the metadata, and edits apply to every
    # version of the same document.
    replacement = await client.post(
        f"/api/sources/{first['id']}/versions",
        files={
            "file": (
                "ada_sample.pdf",
                fixture_bytes("ada_sample.pdf") + b"\n% metadata-version-two\n",
                "application/pdf",
            )
        },
        headers=headers,
    )
    assert replacement.status_code == 201, replacement.text
    second = replacement.json()
    assert second["title"] == "Structures corrigées"
    assert second["kind"] == "td"
    await ingest(settings, database)

    across_versions = await client.patch(
        f"/api/sources/{first['id']}",
        json={"title": "Titre partagé", "kind": "notes"},
        headers=headers,
    )
    assert across_versions.status_code == 200, across_versions.text
    assert across_versions.json()["version"] == 1
    assert across_versions.json()["title"] == "Titre partagé"
    latest = await client.get(f"/api/sources/{second['id']}", headers=headers)
    assert latest.json()["title"] == "Titre partagé"
    assert latest.json()["kind"] == "notes"
    assert latest.json()["sha256"] == second["sha256"]
    assert latest.json()["version"] == 2

    async with database.session() as session:
        versions = list(
            await session.scalars(
                select(Source).where(Source.document_id == uuid.UUID(first["document_id"]))
            )
        )
        audits_in_db = list(
            await session.scalars(
                select(AuditLog).where(AuditLog.action == "source.metadata_update")
            )
        )
    assert len(versions) == 2
    assert all(version.title == "Titre partagé" for version in versions)
    assert all(version.kind == "notes" for version in versions)
    assert len(audits_in_db) == 2
    assert (await source_wiki_pages(client, headers))[0]["id"] == page["id"]


@pytest.mark.parametrize("sensitivity", ["personal", "restricted"])
async def test_tightening_sensitivity_requires_ack_and_withdraws_page_and_embeddings(
    app,
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
    fake_upstream: FakeUpstream,
    sensitivity: str,
) -> None:
    fake_upstream.embedding_fn = lambda _text: [1.0, 0.0, 0.0]
    embedding = EmbeddingService(settings, http_transport=fake_upstream.transport)
    headers = await authenticate(client, login)
    created = await upload_ingested(
        client,
        headers,
        settings,
        database,
        title=f"Boundary source {sensitivity}",
        marker=f"metadata-tighten-{sensitivity}",
        embedding=embedding,
    )
    page = (await source_wiki_pages(client, headers))[0]
    page_path = settings.wiki_dir / page["path"]
    original_body = (await client.get(f"/api/wiki/pages/{page['id']}", headers=headers)).json()[
        "page"
    ]["body"]

    async with database.session() as session:
        chunks = list(
            await session.scalars(select(Chunk).where(Chunk.source_id == uuid.UUID(created["id"])))
        )
        chunk_embeddings = list(
            await session.scalars(
                select(ChunkEmbedding).where(
                    ChunkEmbedding.chunk_id.in_([chunk.id for chunk in chunks])
                )
            )
        )
        wiki_embeddings = list(
            await session.scalars(
                select(WikiPageEmbedding).where(WikiPageEmbedding.page_id == page["id"])
            )
        )
    assert chunks and chunk_embeddings and wiki_embeddings

    missing_ack = await client.patch(
        f"/api/sources/{created['id']}",
        json={"sensitivity": sensitivity},
        headers=headers,
    )
    assert missing_ack.status_code == 422
    assert missing_ack.json()["error"]["code"] == "source.sensitivity_ack_required"
    explicit_false = await client.patch(
        f"/api/sources/{created['id']}",
        json={"sensitivity": sensitivity, "sensitivity_acknowledged": False},
        headers=headers,
    )
    assert explicit_false.status_code == 422
    assert explicit_false.json()["error"]["details"] == {
        "field": "sensitivity",
        "current": "course",
        "requested": sensitivity,
    }
    assert await metadata_audits(client, headers) == []
    assert (await source_wiki_pages(client, headers))[0]["id"] == page["id"]

    updated = await client.patch(
        f"/api/sources/{created['id']}",
        json={"sensitivity": sensitivity, "sensitivity_acknowledged": True},
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["sensitivity"] == sensitivity
    assert body["title"] == created["title"]
    assert body["sha256"] == created["sha256"]
    assert body["version"] == created["version"]

    # The generated page keeps its identity and Markdown but is withdrawn.
    assert await source_wiki_pages(client, headers) == []
    hidden = await client.get(f"/api/wiki/pages/{page['id']}", headers=headers)
    assert hidden.status_code == 404
    frontmatter, markdown = read_page(page_path)
    assert frontmatter["status"] == "withdrawn"
    assert frontmatter["sensitivity"] == sensitivity
    assert frontmatter["id"] == page["id"]
    assert markdown.strip() == original_body.strip()
    history = (await client.get(f"/api/wiki/pages/{page['id']}/history", headers=headers)).json()[
        "items"
    ]
    assert history[0]["action"] == "withdraw"
    tighten_audits = await metadata_audits(client, headers)
    assert len(tighten_audits) == 1
    audit = tighten_audits[0]
    assert audit["details"]["before"]["sensitivity"] == "course"
    assert audit["details"]["after"]["sensitivity"] == sensitivity
    assert audit["details"]["changed_fields"] == ["sensitivity"]
    assert audit["details"]["sensitivity_acknowledged"] is True

    async with database.session() as session:
        assert list(await session.scalars(select(ChunkEmbedding))) == []
        assert list(await session.scalars(select(WikiPageEmbedding))) == []
        assert list(await session.scalars(select(WikiPage).where(WikiPage.id == page["id"])))

    # Owner-local search still includes the source; MCP search and page reads do not.
    local = await client.get("/api/search/sources", params={"q": "récursive"})
    assert local.status_code == 200, local.text
    items = {item["source_id"]: item for item in local.json()["items"]}
    assert created["id"] in items
    assert items[created["id"]]["source"]["sensitivity"] == sensitivity

    token = await issue_token(database, "ada")
    async with mcp_session(app, "ada", token) as session:
        search = await session.call_tool("source_search", {"query": "récursive"})
        assert search.is_error is False
        assert created["id"] not in {
            item["source_id"] for item in search.structured_content["items"]
        }
        page_read = await session.call_tool(
            "source_get_page", {"source_id": created["id"], "page": 1}
        )
        assert page_read.is_error is True
        assert page_read.structured_content is None
        page_error = json.loads(page_read.content[0].text)["error"]
        assert page_error["code"] == "mcp.sensitivity_blocked"

    # Title/kind and sensitivity edits on a sensitive source keep its existing
    # generated page withdrawn while refreshing its frontmatter in place.
    renamed = await client.patch(
        f"/api/sources/{created['id']}",
        json={"title": "Private revised title", "kind": "notes"},
        headers=headers,
    )
    assert renamed.status_code == 200, renamed.text
    assert await source_wiki_pages(client, headers) == []
    frontmatter, _ = read_page(page_path)
    assert frontmatter["status"] == "withdrawn"
    assert frontmatter["title"] == "Private revised title"
    assert frontmatter["source_kind"] == "notes"
    assert frontmatter["sensitivity"] == sensitivity
    async with database.session() as session:
        assert list(await session.scalars(select(ChunkEmbedding))) == []
        assert list(await session.scalars(select(WikiPageEmbedding))) == []


async def test_loosening_sensitivity_republishes_page_and_queues_embedding_indexing(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
    fake_upstream: FakeUpstream,
) -> None:
    fake_upstream.embedding_fn = lambda _text: [1.0, 0.0, 0.0]
    embedding = EmbeddingService(settings, http_transport=fake_upstream.transport)
    headers = await authenticate(client, login)
    created = await upload_ingested(
        client,
        headers,
        settings,
        database,
        title="Losable boundary source",
        marker="metadata-loosen",
        embedding=embedding,
    )
    page = (await source_wiki_pages(client, headers))[0]
    page_path = settings.wiki_dir / page["path"]

    tightened = await client.patch(
        f"/api/sources/{created['id']}",
        json={"sensitivity": "restricted", "sensitivity_acknowledged": True},
        headers=headers,
    )
    assert tightened.status_code == 200, tightened.text
    assert await source_wiki_pages(client, headers) == []
    async with database.session() as session:
        assert list(await session.scalars(select(ChunkEmbedding))) == []
        assert list(await session.scalars(select(WikiPageEmbedding))) == []

    missing_ack = await client.patch(
        f"/api/sources/{created['id']}",
        json={"sensitivity": "course"},
        headers=headers,
    )
    assert missing_ack.status_code == 422
    assert missing_ack.json()["error"]["code"] == "source.sensitivity_ack_required"

    loosened = await client.patch(
        f"/api/sources/{created['id']}",
        json={"sensitivity": "course", "sensitivity_acknowledged": True},
        headers=headers,
    )
    assert loosened.status_code == 200, loosened.text
    assert loosened.json()["sensitivity"] == "course"

    republished = await source_wiki_pages(client, headers)
    assert len(republished) == 1
    assert republished[0]["id"] == page["id"]
    assert republished[0]["path"] == page["path"]
    assert republished[0]["status"] == "approved"
    detail = (await client.get(f"/api/wiki/pages/{page['id']}", headers=headers)).json()["page"]
    assert detail["status"] == "approved"
    assert detail["frontmatter"]["sensitivity"] == "course"
    frontmatter, _ = read_page(page_path)
    assert frontmatter["status"] == "approved"
    assert frontmatter["sensitivity"] == "course"

    async with database.session() as session:
        chunk_embeddings = list(await session.scalars(select(ChunkEmbedding)))
        wiki_embeddings = list(
            await session.scalars(
                select(WikiPageEmbedding).where(WikiPageEmbedding.page_id == page["id"])
            )
        )
        jobs = list(
            await session.scalars(
                select(Job).where(Job.kind == "embedding.reembed").order_by(Job.created_at.desc())
            )
        )
    # Loosening queues the embedding backfill instead of blocking the request
    # on synchronous provider calls.
    assert chunk_embeddings == []
    assert wiki_embeddings == []
    assert jobs
    assert jobs[0].payload == {"model": settings.embedding_model, "mode": "missing"}
    assert jobs[0].status == "queued"

    worker = Worker(
        settings,
        database,
        worker_id="metadata-embedding-test",
        converter=FakeConverter(document()),
        embedding=embedding,
    )
    assert await worker.run_once() is True
    async with database.session() as session:
        chunks = list(
            await session.scalars(select(Chunk).where(Chunk.source_id == uuid.UUID(created["id"])))
        )
        chunk_embeddings = list(await session.scalars(select(ChunkEmbedding)))
        wiki_embeddings = list(
            await session.scalars(
                select(WikiPageEmbedding).where(WikiPageEmbedding.page_id == page["id"])
            )
        )
        finished = await session.get(Job, jobs[0].id)
    assert chunks and chunk_embeddings and wiki_embeddings
    assert finished is not None and finished.status == "succeeded"

    audits = await metadata_audits(client, headers)
    assert len(audits) == 2
    tight = next(item for item in audits if item["details"]["before"]["sensitivity"] == "course")
    assert tight["details"]["after"]["sensitivity"] == "restricted"
    loosening = next(
        item for item in audits if item["details"]["before"]["sensitivity"] == "restricted"
    )
    assert loosening["details"]["after"]["sensitivity"] == "course"
    assert loosening["details"]["sensitivity_acknowledged"] is True


async def test_metadata_wiki_sync_failure_fails_closed_and_rolls_back(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
    fake_upstream: FakeUpstream,
    monkeypatch,
) -> None:
    fake_upstream.embedding_fn = lambda _text: [1.0, 0.0, 0.0]
    embedding = EmbeddingService(settings, http_transport=fake_upstream.transport)
    headers = await authenticate(client, login)
    created = await upload_ingested(
        client,
        headers,
        settings,
        database,
        title="Guarded source",
        marker="metadata-fail-closed",
        embedding=embedding,
    )
    page = (await source_wiki_pages(client, headers))[0]
    page_path = settings.wiki_dir / page["path"]
    _, body_before = read_page(page_path)

    async def fail_wiki(*_args, **_kwargs):
        raise RuntimeError("git unavailable")

    with monkeypatch.context() as patch:
        patch.setattr("atlas.wiki.WikiService.upsert_source_page", fail_wiki)
        failed = await client.patch(
            f"/api/sources/{created['id']}",
            json={
                "title": "Must not stick",
                "kind": "notes",
                "sensitivity": "personal",
                "sensitivity_acknowledged": True,
            },
            headers=headers,
        )
    assert failed.status_code == 503, failed.text
    assert failed.json()["error"]["code"] == "source.metadata_sync_failed"

    detail = (await client.get(f"/api/sources/{created['id']}", headers=headers)).json()
    assert detail["title"] == "Guarded source"
    assert detail["kind"] == "slides"
    assert detail["sensitivity"] == "course"
    assert await metadata_audits(client, headers) == []

    pages = await source_wiki_pages(client, headers)
    assert [item["id"] for item in pages] == [page["id"]]
    frontmatter, body = read_page(page_path)
    assert frontmatter["status"] == "approved"
    assert frontmatter["title"] == "Guarded source"
    assert frontmatter["sensitivity"] == "course"
    assert body == body_before
    async with database.session() as session:
        assert list(await session.scalars(select(ChunkEmbedding)))
        assert list(
            await session.scalars(
                select(WikiPageEmbedding).where(WikiPageEmbedding.page_id == page["id"])
            )
        )
        jobs = list(await session.scalars(select(Job).where(Job.kind == "embedding.reembed")))
    assert jobs == []


async def test_metadata_embedding_refresh_failure_keeps_edit_and_queues_backfill(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
    fake_upstream: FakeUpstream,
) -> None:
    fake_upstream.embedding_fn = lambda _text: [1.0, 0.0, 0.0]
    embedding = EmbeddingService(settings, http_transport=fake_upstream.transport)
    headers = await authenticate(client, login)
    created = await upload_ingested(
        client,
        headers,
        settings,
        database,
        title="Original outline",
        marker="metadata-embedding-outage",
        embedding=embedding,
    )
    page = (await source_wiki_pages(client, headers))[0]
    page_path = settings.wiki_dir / page["path"]

    fake_upstream.embedding_status = 502
    updated = await client.patch(
        f"/api/sources/{created['id']}",
        json={"title": "Renamed outline", "kind": "notes"},
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["title"] == "Renamed outline"
    assert updated.json()["kind"] == "notes"

    frontmatter, markdown = read_page(page_path)
    assert frontmatter["title"] == "Renamed outline"
    assert frontmatter["source_kind"] == "notes"
    assert "# Renamed outline" in markdown
    audits = await metadata_audits(client, headers)
    assert len(audits) == 1
    assert audits[0]["details"]["after"]["title"] == "Renamed outline"
    async with database.session() as session:
        jobs = list(
            await session.scalars(
                select(Job).where(
                    Job.kind == "embedding.reembed",
                    Job.status == "queued",
                )
            )
        )
    assert jobs
    assert jobs[0].payload == {"model": settings.embedding_model, "mode": "missing"}


async def test_course_change_moves_source_versions_wiki_page_and_audits(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    first = await upload_ingested(
        client,
        headers,
        settings,
        database,
        title="Structures de données",
        marker="metadata-course-move",
    )
    first_bytes = fixture_bytes("ada_sample.pdf") + b"\n% metadata-course-move\n"
    replacement = await client.post(
        f"/api/sources/{first['id']}/versions",
        files={
            "file": (
                "ada_sample.pdf",
                fixture_bytes("ada_sample.pdf") + b"\n% metadata-course-version-two\n",
                "application/pdf",
            )
        },
        headers=headers,
    )
    assert replacement.status_code == 201, replacement.text
    second = replacement.json()
    await ingest(settings, database)

    page = (await source_wiki_pages(client, headers))[0]
    old_id = page["id"]
    old_path = page["path"]
    slug = old_id.split(".", 2)[2]
    assert old_id == f"ada.source.{slug}"
    old_frontmatter, old_body = read_page(settings.wiki_dir / old_path)
    original_history = (
        await client.get(f"/api/wiki/pages/{old_id}/history", headers=headers)
    ).json()["items"]
    original_evidence = (
        await client.get(f"/api/wiki/pages/{old_id}/evidence", headers=headers)
    ).json()["items"]

    moved = await client.patch(
        f"/api/sources/{first['id']}",
        json={"course": "euler"},
        headers=headers,
    )
    assert moved.status_code == 200, moved.text
    body = moved.json()
    assert body["id"] == first["id"]
    assert body["document_id"] == first["document_id"]
    assert body["course"] == "euler"
    assert body["title"] == "Structures de données"
    assert body["kind"] == "slides"
    assert body["sensitivity"] == "course"
    assert body["filename"] == first["filename"]
    assert body["media_type"] == first["media_type"]
    assert body["format"] == first["format"] == "pdf"
    assert body["sha256"] == first["sha256"]
    assert body["size_bytes"] == first["size_bytes"]
    assert body["version"] == first["version"] == 1

    latest = await client.get(f"/api/sources/{second['id']}", headers=headers)
    assert latest.status_code == 200, latest.text
    assert latest.json()["course"] == "euler"
    assert latest.json()["sha256"] == second["sha256"]
    assert latest.json()["version"] == 2
    async with database.session() as session:
        versions = list(
            await session.scalars(
                select(Source).where(Source.document_id == uuid.UUID(first["document_id"]))
            )
        )
        stored_source = await session.get(Source, uuid.UUID(first["id"]))
        assert stored_source is not None
        stored_bytes = (settings.source_dir / stored_source.storage_path).read_bytes()
    assert len(versions) == 2
    assert all(version.course == "euler" for version in versions)
    assert stored_bytes == first_bytes

    assert await source_wiki_pages(client, headers, course="ada") == []
    moved_pages = await source_wiki_pages(client, headers, course="euler")
    assert len(moved_pages) == 1
    new_id = f"euler.source.{slug}"
    new_path = f"euler/sources/{slug}.md"
    assert moved_pages[0]["id"] == new_id
    assert moved_pages[0]["path"] == new_path
    assert moved_pages[0]["course"] == "euler"
    assert moved_pages[0]["title"] == "Structures de données"
    assert moved_pages[0]["status"] == "approved"
    assert moved_pages[0]["origin"] == "official"
    assert not (settings.wiki_dir / old_path).exists()
    moved_frontmatter, moved_body = read_page(settings.wiki_dir / new_path)
    assert moved_frontmatter["id"] == new_id
    assert moved_frontmatter["course"] == "euler"
    assert moved_frontmatter["aliases"] == [old_id, old_path]
    assert moved_frontmatter["created_at"] == old_frontmatter["created_at"]
    assert moved_frontmatter["source_id"] == second["id"]
    assert moved_frontmatter["source_version"] == 2
    assert moved_frontmatter["sources"] == old_frontmatter["sources"]
    assert moved_body.strip() == old_body.strip()

    # The alias ID served by the API resolves to the current page identity.
    via_alias = await client.get(f"/api/wiki/pages/{old_id}", headers=headers)
    assert via_alias.status_code == 200, via_alias.text
    assert via_alias.json()["page"]["id"] == new_id
    assert via_alias.json()["page"]["path"] == new_path
    service = WikiService(settings)
    assert service.repository.find(old_path).id == new_id
    alias_page, _ = await service.get_page(old_path)
    assert alias_page.id == new_id
    alias_evidence = await client.get(f"/api/wiki/pages/{old_id}/evidence", headers=headers)
    assert alias_evidence.status_code == 200, alias_evidence.text
    assert alias_evidence.json()["page_id"] == new_id
    evidence = (await client.get(f"/api/wiki/pages/{new_id}/evidence", headers=headers)).json()[
        "items"
    ]
    assert [item["source_id"] for item in evidence] == [
        item["source_id"] for item in original_evidence
    ]

    history = (await client.get(f"/api/wiki/pages/{new_id}/history", headers=headers)).json()[
        "items"
    ]
    assert len(history) == len(original_history) + 1
    assert history[0]["action"] == "move"
    assert original_history[-1]["commit"] in {item["commit"] for item in history}

    audits = await metadata_audits(client, headers)
    assert len(audits) == 1
    audit = audits[0]
    assert audit["actor"] == "student"
    assert audit["target_type"] == "source"
    assert audit["target_id"] == first["id"]
    assert audit["details"]["before"] == {
        "title": "Structures de données",
        "course": "ada",
        "kind": "slides",
        "sensitivity": "course",
    }
    assert audit["details"]["after"] == {
        "title": "Structures de données",
        "course": "euler",
        "kind": "slides",
        "sensitivity": "course",
    }
    assert audit["details"]["changed_fields"] == ["course"]
    assert audit["details"]["document_id"] == first["document_id"]


async def test_repeated_course_moves_keep_aliases_across_reindex_and_moving_back(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    created = await upload_ingested(
        client,
        headers,
        settings,
        database,
        title="Moving source",
        marker="metadata-course-repeated",
    )
    initial = (await source_wiki_pages(client, headers))[0]
    slug = initial["id"].split(".", 2)[2]
    ada_id = f"ada.source.{slug}"
    ada_path = f"ada/sources/{slug}.md"
    assert initial["id"] == ada_id

    first_move = await client.patch(
        f"/api/sources/{created['id']}",
        json={"course": "euler"},
        headers=headers,
    )
    assert first_move.status_code == 200, first_move.text
    euler_id = f"euler.source.{slug}"
    euler_path = f"euler/sources/{slug}.md"
    euler_frontmatter, _ = read_page(settings.wiki_dir / euler_path)
    assert euler_frontmatter["id"] == euler_id
    assert euler_frontmatter["aliases"] == [ada_id, ada_path]
    assert not (settings.wiki_dir / ada_path).exists()

    second_move = await client.patch(
        f"/api/sources/{created['id']}",
        json={"course": "turing"},
        headers=headers,
    )
    assert second_move.status_code == 200, second_move.text
    turing_id = f"turing.source.{slug}"
    turing_path = f"turing/sources/{slug}.md"
    expected_aliases = [ada_id, ada_path, euler_id, euler_path]
    turing_frontmatter, _ = read_page(settings.wiki_dir / turing_path)
    assert turing_frontmatter["id"] == turing_id
    assert turing_frontmatter["course"] == "turing"
    assert turing_frontmatter["aliases"] == expected_aliases
    assert not (settings.wiki_dir / euler_path).exists()
    assert not (settings.wiki_dir / ada_path).exists()

    reindexed = await client.post("/api/wiki/reindex", headers=headers)
    assert reindexed.status_code == 200, reindexed.text
    after_reindex, _ = read_page(settings.wiki_dir / turing_path)
    assert after_reindex["aliases"] == expected_aliases
    for alias_id in (ada_id, euler_id):
        resolved = await client.get(f"/api/wiki/pages/{alias_id}", headers=headers)
        assert resolved.status_code == 200, resolved.text
        assert resolved.json()["page"]["id"] == turing_id
    service = WikiService(settings)
    for alias_path in (ada_path, euler_path):
        assert service.repository.find(alias_path).id == turing_id
        resolved_page, _ = await service.get_page(alias_path)
        assert resolved_page.id == turing_id

    # Moving back to the original course reuses its canonical id and path and
    # removes them from aliases, while intermediate namespaces stay resolvable.
    back = await client.patch(
        f"/api/sources/{created['id']}",
        json={"course": "ada"},
        headers=headers,
    )
    assert back.status_code == 200, back.text
    back_pages = await source_wiki_pages(client, headers, course="ada")
    assert [item["id"] for item in back_pages] == [ada_id]
    back_frontmatter, _ = read_page(settings.wiki_dir / ada_path)
    assert back_frontmatter["aliases"] == [
        euler_id,
        euler_path,
        turing_id,
        turing_path,
    ]
    assert ada_id not in back_frontmatter["aliases"]
    assert ada_path not in back_frontmatter["aliases"]
    for alias_id in (euler_id, turing_id):
        resolved = await client.get(f"/api/wiki/pages/{alias_id}", headers=headers)
        assert resolved.status_code == 200, resolved.text
        assert resolved.json()["page"]["id"] == ada_id


async def test_course_move_resolves_links_targeting_old_id_and_path(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    created = await upload_ingested(
        client,
        headers,
        settings,
        database,
        title="Linked source",
        marker="metadata-course-links",
    )
    page = (await source_wiki_pages(client, headers))[0]
    old_id = page["id"]
    slug = old_id.split(".", 2)[2]
    relative_target = f"../sources/{slug}.md"

    note_response = await client.post(
        "/api/wiki/notes",
        json={
            "course": "ada",
            "title": "Linker note",
            "body": f"See [[{old_id}]] and [source]({relative_target}).",
            "tags": ["links"],
            "concepts": [],
        },
        headers=headers,
    )
    assert note_response.status_code == 201, note_response.text
    note = note_response.json()["page"]
    assert note["links"] == {
        old_id: old_id,
        relative_target: old_id,
    }

    moved = await client.patch(
        f"/api/sources/{created['id']}",
        json={"course": "euler"},
        headers=headers,
    )
    assert moved.status_code == 200, moved.text
    new_id = f"euler.source.{slug}"

    note_detail = (await client.get(f"/api/wiki/pages/{note['id']}", headers=headers)).json()[
        "page"
    ]
    assert note_detail["links"] == {
        old_id: new_id,
        relative_target: new_id,
    }
    lint = (await client.get("/api/wiki/lint", headers=headers)).json()
    assert not any(
        finding["page_id"] == note["id"] and finding["code"] == "wiki.lint.broken_link"
        for finding in lint["findings"]
    )
    async with database.session() as session:
        rows = list(await session.scalars(select(WikiLink).where(WikiLink.page_id == note["id"])))
    assert {row.target for row in rows} == {old_id, relative_target}
    assert all(row.resolved for row in rows)
    assert all(row.target_page_id == new_id for row in rows)


async def test_course_move_uses_a_collision_safe_slug(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    first = await upload_ingested(
        client,
        headers,
        settings,
        database,
        title="Shared lecture",
        marker="metadata-course-collision-a",
    )
    await upload_ingested(
        client,
        headers,
        settings,
        database,
        title="Shared lecture",
        course="euler",
        marker="metadata-course-collision-b",
    )
    ada_id = "ada.source.shared-lecture"
    ada_path = "ada/sources/shared-lecture.md"
    assert [item["id"] for item in await source_wiki_pages(client, headers)] == [ada_id]
    assert [item["id"] for item in await source_wiki_pages(client, headers, course="euler")] == [
        "euler.source.shared-lecture"
    ]

    moved = await client.patch(
        f"/api/sources/{first['id']}",
        json={"course": "euler"},
        headers=headers,
    )
    assert moved.status_code == 200, moved.text
    euler_pages = await source_wiki_pages(client, headers, course="euler")
    assert {item["id"] for item in euler_pages} == {
        "euler.source.shared-lecture",
        "euler.source.shared-lecture-2",
    }
    moved_page = next(item for item in euler_pages if item["id"] == "euler.source.shared-lecture-2")
    assert moved_page["path"] == "euler/sources/shared-lecture-2.md"
    frontmatter, _ = read_page(settings.wiki_dir / moved_page["path"])
    assert frontmatter["aliases"] == [ada_id, ada_path]
    assert not (settings.wiki_dir / ada_path).exists()
    original_path = settings.wiki_dir / "euler/sources/shared-lecture.md"
    original_frontmatter, _ = read_page(original_path)
    assert original_frontmatter["source_id"] != first["id"]


async def test_course_move_aliases_are_not_shadowed_when_new_pages_reuse_the_slug(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    first = await upload_ingested(
        client,
        headers,
        settings,
        database,
        title="Reusable slug",
        marker="metadata-course-shadow-first",
    )
    initial = (await source_wiki_pages(client, headers))[0]
    old_id = initial["id"]
    old_path = initial["path"]
    slug = old_id.split(".", 2)[2]

    moved = await client.patch(
        f"/api/sources/{first['id']}",
        json={"course": "euler"},
        headers=headers,
    )
    assert moved.status_code == 200, moved.text
    moved_id = f"euler.source.{slug}"
    moved_path = f"euler/sources/{slug}.md"

    # A new page in the original namespace must not reuse an ID or path that is
    # still an alias of the moved page.
    await upload_ingested(
        client,
        headers,
        settings,
        database,
        title="Reusable slug",
        marker="metadata-course-shadow-second",
    )
    ada_pages = await source_wiki_pages(client, headers)
    assert [item["id"] for item in ada_pages] == [f"ada.source.{slug}-2"]
    assert [item["path"] for item in ada_pages] == [f"ada/sources/{slug}-2.md"]

    for target in (old_id, old_path):
        response = await client.get(f"/api/wiki/pages/{target}", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["page"]["id"] == moved_id
    service = WikiService(settings)
    assert service.repository.find(old_id).id == moved_id
    assert service.repository.find(old_path).id == moved_id

    back = await client.patch(
        f"/api/sources/{first['id']}",
        json={"course": "ada"},
        headers=headers,
    )
    assert back.status_code == 200, back.text
    back_pages = await source_wiki_pages(client, headers)
    assert {item["id"] for item in back_pages} == {old_id, f"ada.source.{slug}-2"}
    frontmatter, _ = read_page(settings.wiki_dir / old_path)
    assert frontmatter["id"] == old_id
    assert frontmatter["aliases"] == [moved_id, moved_path]
    assert not (settings.wiki_dir / moved_path).exists()


async def test_course_move_aliases_survive_restart_sync_and_backfill(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    created = await upload_ingested(
        client,
        headers,
        settings,
        database,
        title="Restart source",
        marker="metadata-course-restart",
    )
    initial = (await source_wiki_pages(client, headers))[0]
    old_id = initial["id"]
    old_path = initial["path"]
    slug = old_id.split(".", 2)[2]

    moved = await client.patch(
        f"/api/sources/{created['id']}",
        json={"course": "euler"},
        headers=headers,
    )
    assert moved.status_code == 200, moved.text
    new_id = f"euler.source.{slug}"
    new_path = f"euler/sources/{slug}.md"
    expected_aliases = [old_id, old_path]

    restarted = WikiService(settings)
    async with database.session() as session:
        await restarted.sync(session)
        await restarted.withdraw_trashed_source_pages(session)
        assert await restarted.backfill_source_pages(session) == 1

    frontmatter, _ = read_page(settings.wiki_dir / new_path)
    assert frontmatter["id"] == new_id
    assert frontmatter["aliases"] == expected_aliases
    assert not (settings.wiki_dir / old_path).exists()
    assert restarted.repository.find(old_id).id == new_id
    assert restarted.repository.find(old_path).id == new_id
    by_id, _ = await restarted.get_page(old_id)
    by_path, _ = await restarted.get_page(old_path)
    assert by_id.id == by_path.id == new_id
    for target in (old_id, old_path):
        response = await client.get(f"/api/wiki/pages/{target}", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["page"]["id"] == new_id


async def test_title_kind_and_sensitivity_sync_still_work_after_course_move(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    created = await upload_ingested(
        client,
        headers,
        settings,
        database,
        title="Original course source",
        marker="metadata-course-after-move",
    )
    old_page = (await source_wiki_pages(client, headers))[0]
    old_id = old_page["id"]
    old_path = old_page["path"]

    moved = await client.patch(
        f"/api/sources/{created['id']}",
        json={"course": "euler"},
        headers=headers,
    )
    assert moved.status_code == 200, moved.text
    page = (await source_wiki_pages(client, headers, course="euler"))[0]
    new_id = page["id"]
    new_path = page["path"]
    expected_aliases = [old_id, old_path]

    invalid = await client.patch(
        f"/api/sources/{created['id']}",
        json={"course": "biology"},
        headers=headers,
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "source.invalid_course"
    assert invalid.json()["error"]["details"]["field"] == "course"
    assert (await client.get(f"/api/sources/{created['id']}", headers=headers)).json()[
        "course"
    ] == "euler"

    renamed = await client.patch(
        f"/api/sources/{created['id']}",
        json={"title": "Moved source title", "kind": "td"},
        headers=headers,
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["title"] == "Moved source title"
    assert renamed.json()["kind"] == "td"
    frontmatter, markdown = read_page(settings.wiki_dir / new_path)
    assert frontmatter["id"] == new_id
    assert frontmatter["title"] == "Moved source title"
    assert frontmatter["source_kind"] == "td"
    assert "td" in frontmatter["tags"]
    assert frontmatter["aliases"] == expected_aliases
    assert "# Moved source title" in markdown

    tightened = await client.patch(
        f"/api/sources/{created['id']}",
        json={"sensitivity": "restricted", "sensitivity_acknowledged": True},
        headers=headers,
    )
    assert tightened.status_code == 200, tightened.text
    assert await source_wiki_pages(client, headers, course="euler") == []
    hidden_alias = await client.get(f"/api/wiki/pages/{old_id}", headers=headers)
    assert hidden_alias.status_code == 404
    frontmatter, _ = read_page(settings.wiki_dir / new_path)
    assert frontmatter["id"] == new_id
    assert frontmatter["status"] == "withdrawn"
    assert frontmatter["sensitivity"] == "restricted"
    assert frontmatter["aliases"] == expected_aliases

    loosened = await client.patch(
        f"/api/sources/{created['id']}",
        json={"sensitivity": "course", "sensitivity_acknowledged": True},
        headers=headers,
    )
    assert loosened.status_code == 200, loosened.text
    republished = await source_wiki_pages(client, headers, course="euler")
    assert [item["id"] for item in republished] == [new_id]
    resolved_alias = await client.get(f"/api/wiki/pages/{old_id}", headers=headers)
    assert resolved_alias.status_code == 200, resolved_alias.text
    alias_page = resolved_alias.json()["page"]
    assert alias_page["id"] == new_id
    assert alias_page["path"] == new_path
    assert alias_page["title"] == "Moved source title"
    frontmatter, _ = read_page(settings.wiki_dir / new_path)
    assert frontmatter["status"] == "approved"
    assert frontmatter["sensitivity"] == "course"
    assert frontmatter["source_kind"] == "td"
    assert frontmatter["aliases"] == expected_aliases
