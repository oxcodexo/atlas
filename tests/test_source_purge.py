from __future__ import annotations

import asyncio
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path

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
    QuizAttempt,
    ReviewItem,
    Source,
    SourceBatchItem,
    SourcePage,
    WikiEvidence,
    WikiPage,
    WikiPageEmbedding,
)
from atlas.storage import SourceFileMissing, SourceStorage
from atlas.wiki import WikiService
from atlas.worker import Worker
from tests.fakes import FakeConverter
from tests.test_drafting import publish_source
from tests.test_quizzes import quiz_body
from tests.test_source_batches import upload_batch
from tests.test_source_pages import read_page, write_page
from tests.test_sources import authenticate, fixture_bytes, upload_source
from tests.test_wiki import create_note, git


def one_page_document(
    text: str = "Une fonction récursive s'appelle elle-même.",
    *,
    markdown: str | None = None,
) -> ConvertedDocument:
    rendered = markdown or text
    return ConvertedDocument(
        pages=[
            ConvertedPage(
                page_number=1,
                markdown=rendered,
                text=text,
                width=595.0,
                height=842.0,
                blocks=[
                    ConvertedBlock(
                        kind="text",
                        text=text,
                        markdown=rendered,
                        bbox=[0.1, 0.2, 0.8, 0.3],
                    )
                ],
            )
        ]
    )


def two_page_document(marker: str) -> ConvertedDocument:
    second = f"La récursion se termine par un cas de base ({marker})."
    return ConvertedDocument(
        pages=[
            ConvertedPage(
                page_number=1,
                markdown=f"# Structures\n\n{marker}",
                text=f"Structures\n{marker}",
                width=595.0,
                height=842.0,
                blocks=[
                    ConvertedBlock(
                        kind="text",
                        text=marker,
                        markdown=marker,
                        bbox=[0.1, 0.2, 0.8, 0.3],
                    )
                ],
            ),
            ConvertedPage(
                page_number=2,
                markdown=f"# Complexité\n\n{second}",
                text=f"Complexité\n{second}",
                width=595.0,
                height=842.0,
                blocks=[
                    ConvertedBlock(
                        kind="text",
                        text=second,
                        markdown=second,
                        bbox=[0.2, 0.4, 0.9, 0.5],
                    )
                ],
            ),
        ]
    )


def vector_for(text: str) -> list[float]:
    folded = text.casefold()
    if "récurs" in folded or "recurs" in folded:
        return [1.0, 0.0, 0.0]
    if "boucle" in folded or "loop" in folded:
        return [0.0, 1.0, 0.0]
    return [0.0, 0.0, 1.0]


async def ingest(
    settings,
    database: Database,
    converter: FakeConverter,
    *,
    embedding: EmbeddingService | None = None,
) -> None:
    worker = Worker(
        settings,
        database,
        worker_id="purge-test",
        converter=converter,
        embedding=embedding,
    )
    assert await worker.run_once() is True


async def upload_unique_source(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    *,
    marker: str,
    title: str,
    kind: str = "slides",
) -> dict:
    response = await upload_source(
        client,
        headers,
        data=fixture_bytes("ada_sample.pdf") + f"\n% {marker}\n".encode(),
        title=title,
        kind=kind,
    )
    assert response.status_code == 201, response.text
    return response.json()


def git_commits(wiki_dir: Path, *args: str) -> list[str]:
    result = subprocess.run(
        ["git", *args],
        cwd=wiki_dir,
        check=True,
        capture_output=True,
        text=True,
    )
    return [line for line in result.stdout.splitlines() if line.strip()]


async def counts_for(
    database: Database,
    source_ids: list[uuid.UUID],
) -> dict[str, int]:
    async with database.session() as session:
        page_ids = list(
            await session.scalars(select(SourcePage.id).where(SourcePage.source_id.in_(source_ids)))
        )
        chunk_ids = list(
            await session.scalars(select(Chunk.id).where(Chunk.source_id.in_(source_ids)))
        )
        return {
            "sources": len(
                list(await session.scalars(select(Source.id).where(Source.id.in_(source_ids))))
            ),
            "pages": len(page_ids),
            "chunks": len(chunk_ids),
            "embeddings": len(
                list(
                    await session.scalars(
                        select(ChunkEmbedding.chunk_id).where(
                            ChunkEmbedding.chunk_id.in_(chunk_ids)
                        )
                    )
                )
            ),
        }


async def test_permanent_purge_removes_versions_pages_embeddings_wiki_and_audits(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    fake_upstream.embedding_fn = vector_for
    embedding = EmbeddingService(settings, http_transport=fake_upstream.transport)

    first = await upload_unique_source(
        client,
        headers,
        marker="purge first version",
        title="ADA purge lifecycle",
    )
    await ingest(
        settings,
        database,
        FakeConverter(two_page_document("Version un : une liste chainee.")),
        embedding=embedding,
    )

    replacement = fixture_bytes("ada_sample.pdf") + b"\n% purge second version\n"
    second_response = await client.post(
        f"/api/sources/{first['id']}/versions",
        files={"file": ("ada_sample.pdf", replacement, "application/pdf")},
        headers=headers,
    )
    assert second_response.status_code == 201, second_response.text
    second = second_response.json()
    await ingest(
        settings,
        database,
        FakeConverter(two_page_document("Version deux : une fonction récursive.")),
        embedding=embedding,
    )

    version_ids = [uuid.UUID(first["id"]), uuid.UUID(second["id"])]
    before = await counts_for(database, version_ids)
    assert before["sources"] == 2
    assert before["pages"] == 4
    assert before["chunks"] > 0
    assert before["embeddings"] > 0

    wiki_pages = (
        await client.get(
            "/api/wiki/pages",
            params={"type": "source", "course": "ada"},
            headers=headers,
        )
    ).json()["items"]
    assert len(wiki_pages) == 1
    wiki_page = wiki_pages[0]
    wiki_path = settings.wiki_dir / wiki_page["path"]
    assert wiki_path.is_file()

    async with database.session() as session:
        wiki_embeddings = list(
            await session.scalars(
                select(WikiPageEmbedding).where(WikiPageEmbedding.page_id == wiki_page["id"])
            )
        )
    assert wiki_embeddings

    # A trashed document can still have vectors and a generated wiki page when
    # purge runs (for example after a race or a migrated state).
    async with database.session() as session:
        versions = list(await session.scalars(select(Source).where(Source.id.in_(version_ids))))
        now = datetime.now(UTC)
        for version in versions:
            version.trashed_at = now
        await session.commit()

    source_paths = []
    async with database.session() as session:
        for version_id in version_ids:
            source = await session.get(Source, version_id)
            assert source is not None
            source_paths.append(settings.source_dir / source.storage_path)
    for path in source_paths:
        assert path.is_file()

    purged = await client.post(
        f"/api/sources/{second['id']}/purge",
        headers=headers,
    )
    assert purged.status_code == 200, purged.text
    result = purged.json()

    assert result["source_id"] == second["id"]
    assert result["document_id"] == first["document_id"]
    assert result["versions_removed"] == 2
    assert result["pages_removed"] == before["pages"]
    assert result["chunks_removed"] == before["chunks"]
    assert result["embeddings_removed"] == before["embeddings"]
    assert result["stored_files"]
    assert len(result["stored_files"]) == 2
    assert all(item["shared"] is False for item in result["stored_files"])
    assert all(item["deleted"] is True for item in result["stored_files"])
    assert {item["sha256"] for item in result["stored_files"]} == {
        first["sha256"],
        second["sha256"],
    }

    assert result["wiki_page"] is not None
    assert result["wiki_page"]["id"] == wiki_page["id"]
    assert result["wiki_page"]["path"] == wiki_page["path"]
    assert result["wiki_page"]["status"] == "deleted"
    assert len(result["wiki_page"]["commit"]) == 40

    # Every source, page, chunk, embedding, and wiki mirror row is gone.
    after = await counts_for(database, version_ids)
    assert after == {"sources": 0, "pages": 0, "chunks": 0, "embeddings": 0}
    async with database.session() as session:
        assert (
            await session.scalar(select(WikiPage.id).where(WikiPage.id == wiki_page["id"]))
        ) is None
        assert (
            list(
                await session.scalars(
                    select(WikiEvidence.id).where(WikiEvidence.page_id == wiki_page["id"])
                )
            )
            == []
        )
        assert (
            list(
                await session.scalars(
                    select(WikiPageEmbedding.page_id).where(
                        WikiPageEmbedding.page_id == wiki_page["id"]
                    )
                )
            )
            == []
        )
    assert not wiki_path.exists()
    for path in source_paths:
        assert not path.exists()

    root_index = (settings.wiki_dir / "index.md").read_text(encoding="utf-8")
    course_index = (settings.wiki_dir / "ada" / "index.md").read_text(encoding="utf-8")
    write_log = (settings.wiki_dir / "write-log.md").read_text(encoding="utf-8")
    assert wiki_page["title"] not in course_index
    assert wiki_page["id"] not in root_index
    assert wiki_page["id"] not in course_index
    assert wiki_page["id"] in write_log
    assert "wiki: delete" in write_log

    commit_body = git(settings.wiki_dir, "show", "-s", "--format=%B", "HEAD")
    assert f"Wiki-Page: {wiki_page['id']}" in commit_body
    assert "Wiki-Action: delete" in commit_body
    assert "Wiki-Actor: student" in commit_body
    assert "Wiki-Status: deleted" in commit_body
    assert git(settings.wiki_dir, "status", "--porcelain") == ""

    detail = await client.get(f"/api/sources/{second['id']}", headers=headers)
    assert detail.status_code == 404
    assert detail.json()["error"]["code"] == "source.not_found"
    repeated = await client.post(f"/api/sources/{second['id']}/purge", headers=headers)
    assert repeated.status_code == 404

    audit_response = await client.get(
        "/api/system/audit",
        params={"action": "source.purge"},
        headers=headers,
    )
    assert audit_response.status_code == 200, audit_response.text
    audits = audit_response.json()["items"]
    assert len(audits) == 1
    audit = audits[0]
    assert audit["actor"] == "student"
    assert audit["target_type"] == "source"
    assert audit["target_id"] == second["id"]
    assert audit["details"]["document_id"] == first["document_id"]
    assert audit["details"]["versions_removed"] == 2
    assert len(audit["details"]["versions"]) == 2
    assert audit["details"]["pages_removed"] == before["pages"]
    assert audit["details"]["chunks_removed"] == before["chunks"]
    assert audit["details"]["embeddings_removed"] == before["embeddings"]
    assert audit["details"]["wiki_page"]["id"] == wiki_page["id"]
    assert audit["details"]["wiki_page"]["commit"] == result["wiki_page"]["commit"]
    assert all(item["deleted"] is True for item in audit["details"]["stored_files"])


async def test_purge_cancels_outstanding_ingest_jobs(
    client: httpx.AsyncClient,
    login,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    created = await upload_unique_source(
        client,
        headers,
        marker="purge job cancellation",
        title="Queued purge document",
    )
    job_id = uuid.UUID(created["job"]["id"])
    async with database.session() as session:
        source = await session.get(Source, uuid.UUID(created["id"]))
        job = await session.get(Job, job_id)
        assert source is not None and job is not None
        job.status = "running"
        job.stage = "converting"
        source.status = "processing"
        source.trashed_at = datetime.now(UTC)
        await session.commit()

    response = await client.post(f"/api/sources/{created['id']}/purge", headers=headers)
    assert response.status_code == 200, response.text

    async with database.session() as session:
        job = await session.get(Job, job_id)
        assert job is not None
        assert job.status == "cancelled"
        assert job.stage == "cancelled"
        assert job.finished_at is not None
        assert await session.get(Source, uuid.UUID(created["id"])) is None


async def test_worker_processing_a_source_concurrently_with_purge_stays_cancelled(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    created = await upload_unique_source(
        client,
        headers,
        marker="purge worker race",
        title="Race document",
    )
    job_id = uuid.UUID(created["job"]["id"])

    class PausingConverter:
        def __init__(self) -> None:
            self.started = asyncio.Event()
            self.release = asyncio.Event()

        async def convert(self, path: Path, progress=None) -> ConvertedDocument:
            self.started.set()
            await self.release.wait()
            return one_page_document()

    converter = PausingConverter()
    worker = Worker(settings, database, worker_id="purge-race", converter=converter)
    task = asyncio.create_task(worker.run_once())
    try:
        await asyncio.wait_for(converter.started.wait(), timeout=5)
        trashed = await client.post(f"/api/sources/{created['id']}/trash", headers=headers)
        assert trashed.status_code == 200, trashed.text
        purged = await client.post(f"/api/sources/{created['id']}/purge", headers=headers)
        assert purged.status_code == 200, purged.text
        converter.release.set()
        assert await asyncio.wait_for(task, timeout=5) is True
    finally:
        converter.release.set()
        if not task.done():
            task.cancel()

    async with database.session() as session:
        job = await session.get(Job, job_id)
        assert job is not None
        assert job.status == "cancelled"
        assert await session.get(Source, uuid.UUID(created["id"])) is None
        assert (
            list(
                await session.scalars(
                    select(SourcePage).where(SourcePage.source_id == uuid.UUID(created["id"]))
                )
            )
            == []
        )
    assert (await client.get("/api/sources", params={"view": "trash"})).json()["items"] == []


async def test_purge_failure_rolls_back_and_retry_succeeds(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
    monkeypatch,
) -> None:
    headers = await authenticate(client, login)
    created = await upload_unique_source(
        client,
        headers,
        marker="purge rollback",
        title="Rollback document",
    )
    await ingest(
        settings,
        database,
        FakeConverter(one_page_document("Une fonction récursive s'appelle elle-même.")),
    )
    wiki_pages = (
        await client.get("/api/wiki/pages", params={"type": "source"}, headers=headers)
    ).json()["items"]
    assert len(wiki_pages) == 1
    wiki_page = wiki_pages[0]
    wiki_path = settings.wiki_dir / wiki_page["path"]
    async with database.session() as session:
        source = await session.get(Source, uuid.UUID(created["id"]))
        assert source is not None
        blob_path = settings.source_dir / source.storage_path
    assert blob_path.is_file()

    trashed = await client.post(f"/api/sources/{created['id']}/trash", headers=headers)
    assert trashed.status_code == 200, trashed.text
    assert wiki_path.is_file()

    async def fail_delete(*_args, **_kwargs):
        raise RuntimeError("git unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(WikiService, "delete_source_page", fail_delete)
        failed = await client.post(
            f"/api/sources/{created['id']}/purge",
            headers=headers,
        )

    assert failed.status_code == 500
    error = failed.json()["error"]
    assert error["code"] == "source.purge_failed"
    assert error["details"] == {
        "source_id": created["id"],
        "document_id": created["document_id"],
    }
    assert wiki_path.is_file()
    assert blob_path.is_file()
    detail = await client.get(f"/api/sources/{created['id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["trashed_at"] is not None
    assert len((await client.get(f"/api/sources/{created['id']}/pages")).json()["items"]) == 1
    audits = await client.get(
        "/api/system/audit", params={"action": "source.purge"}, headers=headers
    )
    assert audits.json()["items"] == []

    retried = await client.post(f"/api/sources/{created['id']}/purge", headers=headers)
    assert retried.status_code == 200, retried.text
    assert not wiki_path.exists()
    assert not blob_path.exists()
    assert (await client.get(f"/api/sources/{created['id']}", headers=headers)).status_code == 404
    audits = await client.get(
        "/api/system/audit", params={"action": "source.purge"}, headers=headers
    )
    assert len(audits.json()["items"]) == 1


async def test_purge_converges_when_wiki_delete_commits_before_mirror_sync_fails(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
    monkeypatch,
) -> None:
    headers = await authenticate(client, login)
    created = await upload_unique_source(
        client,
        headers,
        marker="purge stale wiki mirror",
        title="Stale mirror document",
    )
    await ingest(settings, database, FakeConverter(one_page_document()))
    wiki_page = (
        await client.get("/api/wiki/pages", params={"type": "source"}, headers=headers)
    ).json()["items"][0]
    wiki_path = settings.wiki_dir / wiki_page["path"]
    async with database.session() as session:
        source = await session.get(Source, uuid.UUID(created["id"]))
        assert source is not None
        blob_path = settings.source_dir / source.storage_path
    trashed = await client.post(f"/api/sources/{created['id']}/trash", headers=headers)
    assert trashed.status_code == 200

    async def fail_sync(*_args, **_kwargs):
        raise RuntimeError("database mirror unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(WikiService, "_sync", fail_sync)
        failed = await client.post(
            f"/api/sources/{created['id']}/purge",
            headers=headers,
        )
    assert failed.status_code == 500
    assert failed.json()["error"]["code"] == "source.purge_failed"

    deletion_commits = git_commits(
        settings.wiki_dir,
        "log",
        "--format=%H",
        "--fixed-strings",
        "--all-match",
        "--grep",
        f"Wiki-Page: {wiki_page['id']}",
        "--grep",
        "Wiki-Action: delete",
    )
    assert len(deletion_commits) == 1
    deletion_commit = deletion_commits[0]
    assert not wiki_path.exists()
    assert blob_path.is_file()
    async with database.session() as session:
        stale = await session.get(WikiPage, wiki_page["id"])
        assert stale is not None
        assert stale.status == "withdrawn"
        source = await session.get(Source, uuid.UUID(created["id"]))
        assert source is not None
    assert git(settings.wiki_dir, "status", "--porcelain") == ""

    retried = await client.post(f"/api/sources/{created['id']}/purge", headers=headers)
    assert retried.status_code == 200, retried.text
    result = retried.json()
    assert result["wiki_page"]["id"] == wiki_page["id"]
    assert result["wiki_page"]["commit"] == deletion_commit
    assert not blob_path.exists()
    async with database.session() as session:
        assert await session.get(WikiPage, wiki_page["id"]) is None
        assert await session.get(Source, uuid.UUID(created["id"])) is None
        assert (
            list(
                await session.scalars(
                    select(WikiEvidence).where(WikiEvidence.page_id == wiki_page["id"])
                )
            )
            == []
        )
    remaining_commits = git_commits(
        settings.wiki_dir,
        "log",
        "--format=%H",
        "--fixed-strings",
        "--all-match",
        "--grep",
        f"Wiki-Page: {wiki_page['id']}",
        "--grep",
        "Wiki-Action: delete",
    )
    assert remaining_commits == [deletion_commit]
    audits = await client.get(
        "/api/system/audit", params={"action": "source.purge"}, headers=headers
    )
    rows = audits.json()["items"]
    assert len(rows) == 1
    assert rows[0]["details"]["wiki_page"]["commit"] == deletion_commit
    assert git(settings.wiki_dir, "status", "--porcelain") == ""


async def test_purge_retry_after_failure_following_wiki_delete_reuses_commit(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
    monkeypatch,
) -> None:
    headers = await authenticate(client, login)
    created = await upload_unique_source(
        client,
        headers,
        marker="purge after wiki delete",
        title="Post-wiki failure document",
    )
    await ingest(settings, database, FakeConverter(one_page_document()))
    wiki_page = (
        await client.get("/api/wiki/pages", params={"type": "source"}, headers=headers)
    ).json()["items"][0]
    wiki_path = settings.wiki_dir / wiki_page["path"]
    async with database.session() as session:
        source = await session.get(Source, uuid.UUID(created["id"]))
        assert source is not None
        blob_path = settings.source_dir / source.storage_path
    assert (
        await client.post(f"/api/sources/{created['id']}/trash", headers=headers)
    ).status_code == 200

    async def fail_cancel(*_args, **_kwargs):
        raise RuntimeError("job cancellation failed")

    with monkeypatch.context() as patch:
        patch.setattr("atlas.api.sources._cancel_ingest_jobs", fail_cancel)
        with pytest.raises(RuntimeError, match="job cancellation failed"):
            await client.post(f"/api/sources/{created['id']}/purge", headers=headers)

    deletion_commits = git_commits(
        settings.wiki_dir,
        "log",
        "--format=%H",
        "--fixed-strings",
        "--all-match",
        "--grep",
        f"Wiki-Page: {wiki_page['id']}",
        "--grep",
        "Wiki-Action: delete",
    )
    assert len(deletion_commits) == 1
    deletion_commit = deletion_commits[0]
    assert not wiki_path.exists()
    assert blob_path.is_file()
    assert git(settings.wiki_dir, "status", "--porcelain") == ""
    async with database.session() as session:
        stale = await session.get(WikiPage, wiki_page["id"])
        assert stale is not None
        assert stale.status == "withdrawn"
        assert await session.get(Source, uuid.UUID(created["id"])) is not None
    audits = await client.get(
        "/api/system/audit", params={"action": "source.purge"}, headers=headers
    )
    assert audits.json()["items"] == []

    retried = await client.post(f"/api/sources/{created['id']}/purge", headers=headers)
    assert retried.status_code == 200, retried.text
    result = retried.json()
    assert result["wiki_page"]["id"] == wiki_page["id"]
    assert result["wiki_page"]["commit"] == deletion_commit
    assert not blob_path.exists()
    async with database.session() as session:
        assert await session.get(WikiPage, wiki_page["id"]) is None
        assert await session.get(Source, uuid.UUID(created["id"])) is None
    remaining_commits = git_commits(
        settings.wiki_dir,
        "log",
        "--format=%H",
        "--fixed-strings",
        "--all-match",
        "--grep",
        f"Wiki-Page: {wiki_page['id']}",
        "--grep",
        "Wiki-Action: delete",
    )
    assert remaining_commits == [deletion_commit]
    audits = await client.get(
        "/api/system/audit", params={"action": "source.purge"}, headers=headers
    )
    rows = audits.json()["items"]
    assert len(rows) == 1
    assert rows[0]["details"]["wiki_page"]["commit"] == deletion_commit


async def test_purge_blocks_on_citing_wiki_pages_and_succeeds_when_citations_are_removed(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    first = await upload_unique_source(
        client,
        headers,
        marker="cited old version marker",
        title="Cited document",
    )
    await ingest(
        settings,
        database,
        FakeConverter(two_page_document("cited old version marker")),
    )
    replacement = fixture_bytes("ada_sample.pdf") + b"\n% cited replacement\n"
    second_response = await client.post(
        f"/api/sources/{first['id']}/versions",
        files={"file": ("ada_sample.pdf", replacement, "application/pdf")},
        headers=headers,
    )
    assert second_response.status_code == 201, second_response.text
    second = second_response.json()
    await ingest(
        settings,
        database,
        FakeConverter(two_page_document("cited new version marker")),
    )

    own_page = (
        await client.get("/api/wiki/pages", params={"type": "source"}, headers=headers)
    ).json()["items"][0]

    old_note_response = await create_note(
        client,
        headers,
        title="Old citation note",
        body="This note cites the previous version.",
    )
    assert old_note_response.status_code == 201, old_note_response.text
    old_note = old_note_response.json()["page"]
    old_path = settings.wiki_dir / old_note["path"]
    old_frontmatter, old_body = read_page(old_path)
    old_frontmatter["sources"] = [
        {
            "source_id": first["id"],
            "page": 1,
            "quote": "cited old version marker",
            "bbox": [0.1, 0.2, 0.8, 0.3],
        }
    ]
    write_page(old_path, old_frontmatter, old_body)

    new_note_response = await create_note(
        client,
        headers,
        title="New citation note",
        body="This note cites the current version.",
    )
    assert new_note_response.status_code == 201, new_note_response.text
    new_note = new_note_response.json()["page"]
    new_path = settings.wiki_dir / new_note["path"]
    new_frontmatter, new_body = read_page(new_path)
    new_frontmatter["sources"] = [
        {
            "source_id": second["id"],
            "page": 2,
            "quote": "cited new version marker",
            "bbox": [0.2, 0.4, 0.9, 0.5],
        }
    ]
    write_page(new_path, new_frontmatter, new_body)

    trashed = await client.post(f"/api/sources/{second['id']}/trash", headers=headers)
    assert trashed.status_code == 200, trashed.text

    async with database.session() as session:
        source = await session.get(Source, uuid.UUID(second["id"]))
        assert source is not None
        blob_path = settings.source_dir / source.storage_path
    assert blob_path.is_file()
    version_ids = [uuid.UUID(first["id"]), uuid.UUID(second["id"])]
    before = await counts_for(database, version_ids)

    blocked = await client.post(f"/api/sources/{second['id']}/purge", headers=headers)
    assert blocked.status_code == 409, blocked.text
    error = blocked.json()["error"]
    assert error["code"] == "source.purge_blocked"
    details = error["details"]
    assert details["source_id"] == second["id"]
    assert details["document_id"] == first["document_id"]
    citing = {item["id"]: item for item in details["citing_pages"]}
    assert set(citing) == {old_note["id"], new_note["id"]}
    assert own_page["id"] not in citing
    assert citing[old_note["id"]] == {
        "id": old_note["id"],
        "title": "Old citation note",
        "path": old_note["path"],
        "course": "ada",
        "type": "note",
        "status": old_note["status"],
    }
    assert citing[new_note["id"]]["title"] == "New citation note"
    assert citing[new_note["id"]]["path"] == new_note["path"]

    # Blocking leaves the trashed document, its blob, and its wiki page intact.
    assert blob_path.is_file()
    assert (settings.wiki_dir / own_page["path"]).is_file()
    assert await counts_for(database, version_ids) == before
    audits = await client.get(
        "/api/system/audit", params={"action": "source.purge"}, headers=headers
    )
    assert audits.json()["items"] == []

    # The guard reads wiki Markdown directly, so edits apply even before reindex.
    # Removing only the old-version citation still leaves the other page blocking.
    old_frontmatter["sources"] = []
    write_page(old_path, old_frontmatter, old_body)
    still_blocked = await client.post(f"/api/sources/{second['id']}/purge", headers=headers)
    assert still_blocked.status_code == 409
    remaining = still_blocked.json()["error"]["details"]["citing_pages"]
    assert [item["id"] for item in remaining] == [new_note["id"]]

    # Removing the last citation allows the same request to succeed.
    new_frontmatter["sources"] = []
    write_page(new_path, new_frontmatter, new_body)
    purged = await client.post(f"/api/sources/{second['id']}/purge", headers=headers)
    assert purged.status_code == 200, purged.text
    result = purged.json()
    assert result["wiki_page"]["id"] == own_page["id"]
    assert not blob_path.exists()
    assert not (settings.wiki_dir / own_page["path"]).exists()
    assert (settings.wiki_dir / old_note["path"]).is_file()
    assert (settings.wiki_dir / new_note["path"]).is_file()
    assert await counts_for(database, version_ids) == {
        "sources": 0,
        "pages": 0,
        "chunks": 0,
        "embeddings": 0,
    }
    audits = await client.get(
        "/api/system/audit", params={"action": "source.purge"}, headers=headers
    )
    assert len(audits.json()["items"]) == 1


async def test_purge_keeps_historical_quiz_and_review_citations_as_unavailable(
    client: httpx.AsyncClient,
    login,
    app,
    settings,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    source, _wiki_page_id = await publish_source(app, database)
    fake_upstream.quiz_content = quiz_body(mode="multiple_choice")
    quiz_created = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "multiple_choice",
            "count": 1,
        },
        headers=headers,
    )
    assert quiz_created.status_code == 201, quiz_created.text
    quiz = quiz_created.json()["quiz"]
    item = quiz["items"][0]
    attempt_response = await client.post(
        f"/api/quizzes/{quiz['id']}/attempts",
        json={
            "answers": [{"item_id": item["id"], "choice_id": "A"}],
            "duration_seconds": 21,
        },
        headers=headers,
    )
    assert attempt_response.status_code == 201, attempt_response.text
    attempt = attempt_response.json()["attempt"]
    original_citation = attempt["answers"][0]["citations"][0]
    assert original_citation["source_id"] == str(source.id)
    assert original_citation["resolved"] is True
    assert original_citation["citation_anchor"] is not None
    assert original_citation["quote"] == "Une fonction récursive s'appelle elle-même."

    fake_upstream.quiz_content = quiz_body(mode="short_answer")
    short_created = await client.post(
        "/api/quizzes/generate",
        json={
            "course": "ada",
            "concept_ids": ["ada.concept.recursion"],
            "mode": "short_answer",
            "count": 1,
        },
        headers=headers,
    )
    assert short_created.status_code == 201, short_created.text
    short_quiz = short_created.json()["quiz"]
    short_item = short_quiz["items"][0]
    fake_upstream.judge_mode = "low"
    short_attempt_response = await client.post(
        f"/api/quizzes/{short_quiz['id']}/attempts",
        json={
            "answers": [{"item_id": short_item["id"], "value": "It calls itself."}],
            "duration_seconds": 17,
        },
        headers=headers,
    )
    assert short_attempt_response.status_code == 201, short_attempt_response.text
    short_attempt = short_attempt_response.json()["attempt"]
    review_id = short_attempt["answers"][0]["judge"]["review_item_id"]
    review_before = await client.get(f"/api/review/items/{review_id}", headers=headers)
    assert review_before.status_code == 200, review_before.text
    assert review_before.json()["item"]["proposal"]["citations"][0]["resolved"] is True

    assert (
        await client.post(f"/api/sources/{source.id}/trash", headers=headers)
    ).status_code == 200
    purged = await client.post(f"/api/sources/{source.id}/purge", headers=headers)
    assert purged.status_code == 200, purged.text
    assert purged.json()["stored_files"][0]["deleted"] is False
    assert purged.json()["stored_files"][0]["reason"] == "failed"

    async with database.session() as session:
        stored_attempt = await session.get(QuizAttempt, uuid.UUID(attempt["id"]))
        stored_short_attempt = await session.get(QuizAttempt, uuid.UUID(short_attempt["id"]))
        stored_review = await session.get(ReviewItem, uuid.UUID(review_id))
        assert stored_attempt is not None
        assert stored_short_attempt is not None
        assert stored_review is not None
        stored_citation = stored_attempt.answers[0]["citations"][0]
        assert stored_citation["source_id"] == str(source.id)
        assert stored_citation["resolved"] is True
        assert stored_citation["citation_anchor"] is not None
        stored_proposal_citation = stored_review.proposed_content["citations"][0]
        assert stored_proposal_citation["source_id"] == str(source.id)
        assert stored_proposal_citation["resolved"] is True

    for path in (
        f"/api/quizzes/{quiz['id']}/attempts",
        f"/api/quizzes/{short_quiz['id']}/attempts",
    ):
        listing = await client.get(path, headers=headers)
        assert listing.status_code == 200, listing.text
        stored = listing.json()["items"][0]
        citation = stored["answers"][0]["citations"][0]
        assert citation["source_id"] == str(source.id)
        assert citation["page"] == 1
        assert citation["quote"] == "Une fonction récursive s'appelle elle-même."
        assert citation["resolved"] is False
        assert citation["citation_anchor"] is None
        assert citation["citation_url"] is None
        assert citation["source"] is None
        assert citation["source_page_id"] is None
        assert "evidence.source_not_found" in {issue["code"] for issue in citation["issues"]}

    quiz_detail = await client.get(f"/api/quizzes/{quiz['id']}", headers=headers)
    assert quiz_detail.status_code == 200, quiz_detail.text
    quiz_citation = quiz_detail.json()["quiz"]["items"][0]["citations"][0]
    assert quiz_citation["source_id"] == str(source.id)
    assert quiz_citation["resolved"] is False
    assert quiz_citation["citation_anchor"] is None
    assert quiz_citation["source"] is None
    assert "evidence.source_not_found" in {issue["code"] for issue in quiz_citation["issues"]}

    review_detail = await client.get(f"/api/review/items/{review_id}", headers=headers)
    assert review_detail.status_code == 200, review_detail.text
    review = review_detail.json()["item"]
    proposal_citation = review["proposal"]["citations"][0]
    assert proposal_citation["source_id"] == str(source.id)
    assert proposal_citation["resolved"] is False
    assert proposal_citation["citation_anchor"] is None
    assert proposal_citation["source"] is None
    assert "evidence.source_not_found" in {issue["code"] for issue in proposal_citation["issues"]}
    evidence_source = next(
        entry for entry in review["evidence"]["sources"] if entry["source_id"] == str(source.id)
    )
    assert evidence_source["resolved"] is False
    assert evidence_source["kind"] is None
    assert evidence_source["title"] is None
    assert evidence_source["citation_anchor"] is None

    listing = await client.get(
        "/api/review/items",
        params={"kind": "short_answer_grade"},
        headers=headers,
    )
    assert listing.status_code == 200
    listed = listing.json()["items"][0]
    assert listed["id"] == review_id
    listed_citation = listed["proposal"]["citations"][0]
    assert listed_citation["resolved"] is False
    assert listed_citation["citation_anchor"] is None
    assert "evidence.source_not_found" in {issue["code"] for issue in listed_citation["issues"]}


async def test_purge_keeps_shared_blob_for_remaining_source_document(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    shared_bytes = fixture_bytes("ada_sample.pdf") + b"\n% shared between documents\n"
    first_response = await upload_source(
        client,
        headers,
        data=shared_bytes,
        title="First copy",
    )
    assert first_response.status_code == 201, first_response.text
    first = first_response.json()
    sha256 = first["sha256"]
    blob_path = settings.source_dir / "files" / f"{sha256}.pdf"

    assert (
        await client.post(f"/api/sources/{first['id']}/trash", headers=headers)
    ).status_code == 200
    second_response = await upload_source(
        client,
        headers,
        data=shared_bytes,
        title="Remaining copy",
    )
    assert second_response.status_code == 201, second_response.text
    second = second_response.json()
    assert second["sha256"] == sha256
    assert second["id"] != first["id"]
    assert blob_path.is_file()

    purged_first = await client.post(
        f"/api/sources/{first['id']}/purge",
        headers=headers,
    )
    assert purged_first.status_code == 200, purged_first.text
    result = purged_first.json()
    assert result["stored_files"] == [
        {
            "sha256": sha256,
            "path": f"files/{sha256}.pdf",
            "shared": True,
            "deleted": False,
            "reason": "shared",
        }
    ]
    assert blob_path.is_file()
    assert (await client.get(f"/api/sources/{second['id']}", headers=headers)).status_code == 200

    audit = (
        await client.get(
            "/api/system/audit",
            params={"action": "source.purge"},
            headers=headers,
        )
    ).json()["items"][0]
    assert audit["details"]["stored_files"] == result["stored_files"]

    assert (
        await client.post(f"/api/sources/{second['id']}/trash", headers=headers)
    ).status_code == 200
    purged_second = await client.post(
        f"/api/sources/{second['id']}/purge",
        headers=headers,
    )
    assert purged_second.status_code == 200, purged_second.text
    second_files = purged_second.json()["stored_files"]
    assert second_files[0]["shared"] is False
    assert second_files[0]["deleted"] is True
    assert not blob_path.exists()


async def test_purge_updates_batch_duplicate_statuses_and_retains_pending_blob(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    existing_response = await upload_unique_source(
        client,
        headers,
        marker="batch duplicate existing",
        title="Existing source",
    )
    existing_bytes = fixture_bytes("ada_sample.pdf") + b"\n% batch duplicate existing\n"
    existing = existing_response
    existing_blob = settings.source_dir / "files" / f"{existing['sha256']}.pdf"
    fresh_bytes = fixture_bytes("ada_td.docx") + b"\n% batch fresh source\n"

    batch_response = await upload_batch(
        client,
        headers,
        [
            ("fresh.docx", fresh_bytes),
            ("skip.pdf", existing_bytes),
            ("add.pdf", existing_bytes),
            ("pending.pdf", existing_bytes),
        ],
    )
    assert batch_response.status_code == 201, batch_response.text
    batch = batch_response.json()
    fresh_item, skip_item, add_item, pending_item = batch["items"]
    assert fresh_item["source_id"] is not None
    assert skip_item["duplicate"]["pending"] is True
    assert add_item["duplicate"]["pending"] is True
    assert pending_item["duplicate"]["pending"] is True

    skipped = await client.post(
        f"/api/sources/batches/{batch['id']}/items/{skip_item['id']}/duplicate",
        json={"decision": "skip"},
        headers=headers,
    )
    assert skipped.status_code == 202, skipped.text
    added = await client.post(
        f"/api/sources/batches/{batch['id']}/items/{add_item['id']}/duplicate",
        json={"decision": "add_version"},
        headers=headers,
    )
    assert added.status_code == 202, added.text
    add_source_id = next(item for item in added.json()["items"] if item["id"] == add_item["id"])[
        "source_id"
    ]
    assert add_source_id is not None
    async with database.session() as session:
        add_source = await session.get(Source, uuid.UUID(add_source_id))
        assert add_source is not None
        assert add_source.document_id == uuid.UUID(existing["document_id"])
        assert add_source.version == 2

    fresh_created = fresh_item["source_id"]
    assert (
        await client.post(f"/api/sources/{fresh_created}/trash", headers=headers)
    ).status_code == 200
    fresh_purged = await client.post(
        f"/api/sources/{fresh_created}/purge",
        headers=headers,
    )
    assert fresh_purged.status_code == 200, fresh_purged.text
    fresh_result = fresh_purged.json()
    assert fresh_result["stored_files"][0]["deleted"] is True
    assert not (settings.source_dir / fresh_result["stored_files"][0]["path"]).exists()

    assert (
        await client.post(f"/api/sources/{existing['id']}/trash", headers=headers)
    ).status_code == 200
    purged = await client.post(
        f"/api/sources/{existing['id']}/purge",
        headers=headers,
    )
    assert purged.status_code == 200, purged.text
    result = purged.json()
    assert result["versions_removed"] == 2
    assert result["stored_files"] == [
        {
            "sha256": existing["sha256"],
            "path": f"files/{existing['sha256']}.pdf",
            "shared": True,
            "deleted": False,
            "reason": "shared",
        }
    ]
    assert existing_blob.is_file()

    refreshed = await client.get(f"/api/sources/batches/{batch['id']}", headers=headers)
    assert refreshed.status_code == 200, refreshed.text
    items_by_id = {item["id"]: item for item in refreshed.json()["items"]}
    assert items_by_id[fresh_item["id"]]["status"] == "failed"
    assert items_by_id[fresh_item["id"]]["source_id"] is None
    assert items_by_id[fresh_item["id"]]["retryable"] is False

    assert items_by_id[skip_item["id"]]["status"] == "skipped"
    assert items_by_id[skip_item["id"]]["source_id"] is None
    assert items_by_id[skip_item["id"]]["duplicate"] is None
    assert items_by_id[skip_item["id"]]["error"] is None

    for item_id in (add_item["id"], pending_item["id"]):
        item = items_by_id[item_id]
        assert item["status"] == "failed"
        assert item["source_id"] is None
        assert item["duplicate"] is None
        assert item["retryable"] is False

    async with database.session() as session:
        rows = list(
            await session.scalars(
                select(SourceBatchItem)
                .where(SourceBatchItem.batch_id == uuid.UUID(batch["id"]))
                .order_by(SourceBatchItem.position)
            )
        )
        assert len(rows) == 4
        for row in rows:
            assert row.source_id is None
            assert row.duplicate_source_id is None
        assert [row.duplicate_decision for row in rows] == [None, "skip", "add_version", None]
        assert rows[3].storage_path == f"files/{existing['sha256']}.pdf"


async def test_purge_deletes_blob_when_only_a_skipped_batch_duplicate_references_it(
    client: httpx.AsyncClient,
    login,
    settings,
) -> None:
    headers = await authenticate(client, login)
    existing = await upload_unique_source(
        client,
        headers,
        marker="skipped duplicate blob",
        title="Skipped duplicate source",
    )
    blob_path = settings.source_dir / "files" / f"{existing['sha256']}.pdf"
    original_bytes = fixture_bytes("ada_sample.pdf") + b"\n% skipped duplicate blob\n"
    batch_response = await upload_batch(
        client,
        headers,
        [("duplicate.pdf", original_bytes)],
    )
    assert batch_response.status_code == 201, batch_response.text
    batch = batch_response.json()
    item = batch["items"][0]
    skipped = await client.post(
        f"/api/sources/batches/{batch['id']}/items/{item['id']}/duplicate",
        json={"decision": "skip"},
        headers=headers,
    )
    assert skipped.status_code == 202, skipped.text

    assert (
        await client.post(f"/api/sources/{existing['id']}/trash", headers=headers)
    ).status_code == 200
    purged = await client.post(
        f"/api/sources/{existing['id']}/purge",
        headers=headers,
    )
    assert purged.status_code == 200, purged.text
    result = purged.json()
    assert result["stored_files"][0]["shared"] is False
    assert result["stored_files"][0]["deleted"] is True
    assert not blob_path.exists()

    refreshed = await client.get(f"/api/sources/batches/{batch['id']}", headers=headers)
    assert refreshed.status_code == 200, refreshed.text
    refreshed_item = refreshed.json()["items"][0]
    assert refreshed_item["status"] == "skipped"
    assert refreshed_item["source_id"] is None
    assert refreshed_item["duplicate"] is None
    assert refreshed_item["error"] is None


async def test_purge_reports_invalid_blob_path_without_keeping_the_source(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
) -> None:
    storage = SourceStorage(settings.source_dir)
    storage.ensure()
    outside = settings.source_dir / "outside.pdf"
    outside.write_bytes(b"must stay")
    with pytest.raises(SourceFileMissing):
        storage.delete_blob("../outside.pdf")
    with pytest.raises(SourceFileMissing):
        storage.delete_blob("files")
    assert outside.is_file()

    headers = await authenticate(client, login)
    source_id = uuid.uuid4()
    async with database.session() as session:
        session.add(
            Source(
                id=source_id,
                document_id=uuid.uuid4(),
                course="ada",
                kind="notes",
                sensitivity="course",
                title="Invalid blob path",
                filename="outside.pdf",
                media_type="application/pdf",
                sha256="1" * 64,
                size_bytes=10,
                version=1,
                status="ready",
                storage_path="../outside.pdf",
                page_count=0,
                trashed_at=datetime.now(UTC),
            )
        )
        await session.commit()

    purged = await client.post(f"/api/sources/{source_id}/purge", headers=headers)
    assert purged.status_code == 200, purged.text
    result = purged.json()
    assert result["stored_files"][0]["deleted"] is False
    assert result["stored_files"][0]["reason"] == "failed"
    assert result["stored_files"][0]["error"] == "SourceFileMissing"
    assert outside.is_file()
    assert (await client.get(f"/api/sources/{source_id}", headers=headers)).status_code == 404


async def test_purge_requires_trash_session_and_csrf_and_rejects_missing_sources(
    app,
    client: httpx.AsyncClient,
    login,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    created = await upload_unique_source(
        client,
        headers,
        marker="purge auth guard",
        title="Auth guard document",
    )
    source_id = created["id"]

    active = await client.post(f"/api/sources/{source_id}/purge", headers=headers)
    assert active.status_code == 409
    error = active.json()["error"]
    assert error["code"] == "source.not_trashed"
    assert error["details"] == {
        "source_id": source_id,
        "document_id": created["document_id"],
    }

    missing_csrf = await client.post(f"/api/sources/{source_id}/purge")
    assert missing_csrf.status_code == 403
    assert missing_csrf.json()["error"]["code"] == "auth.csrf_invalid"

    wrong_csrf = await client.post(
        f"/api/sources/{source_id}/purge",
        headers={"X-CSRF-Token": f"{headers['X-CSRF-Token']}-wrong"},
    )
    assert wrong_csrf.status_code == 403
    assert wrong_csrf.json()["error"]["code"] == "auth.csrf_invalid"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as anonymous:
        anonymous_token = (await anonymous.get("/api/auth/csrf")).json()["csrf_token"]
        anonymous_response = await anonymous.post(
            f"/api/sources/{source_id}/purge",
            headers={"X-CSRF-Token": anonymous_token},
        )
        assert anonymous_response.status_code == 401
        assert anonymous_response.json()["error"]["code"] == "auth.unauthenticated"

    missing = await client.post(f"/api/sources/{uuid.uuid4()}/purge", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "source.not_found"

    assert (await client.get(f"/api/sources/{source_id}")).status_code == 200
    async with database.session() as session:
        assert await session.get(Source, uuid.UUID(source_id)) is not None
        assert (
            list(await session.scalars(select(AuditLog).where(AuditLog.action == "source.purge")))
            == []
        )
