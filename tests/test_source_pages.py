from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx
import yaml

from atlas.conversion import ConvertedBlock, ConvertedDocument, ConvertedPage
from atlas.db import Database
from atlas.models import Job, Source
from atlas.wiki import WikiService
from atlas.worker import Worker
from tests.fakes import FakeConverter
from tests.test_sources import authenticate, fixture_bytes, upload_source


def source_document(marker: str = "Une liste chainee stocke des noeuds.") -> ConvertedDocument:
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
                        bbox=[0.1, 0.2, 0.7, 0.3],
                    )
                ],
            ),
            ConvertedPage(
                page_number=2,
                markdown="# Complexité\n\nLa contrainte principale est le temps.",
                text="Complexité\nLa contrainte principale est le temps.",
                width=595.0,
                height=842.0,
                blocks=[
                    ConvertedBlock(
                        kind="text",
                        text="La contrainte principale est le temps.",
                        markdown="La contrainte principale est le temps.",
                        bbox=[0.2, 0.4, 0.8, 0.5],
                    )
                ],
            ),
        ]
    )


def ingest(document: ConvertedDocument | None = None) -> FakeConverter:
    return FakeConverter(document or source_document())


async def run_worker(settings, database: Database, converter: FakeConverter) -> None:
    worker = Worker(
        settings,
        database,
        worker_id="source-page-test",
        converter=converter,
    )
    assert await worker.run_once() is True


def read_page(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n")
    _, raw, body = text.split("---\n", 2)
    return yaml.safe_load(raw), body.lstrip("\n")


def write_page(path: Path, frontmatter: dict, body: str) -> None:
    path.write_text(
        "---\n"
        + yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True)
        + "---\n\n"
        + body
        + "\n",
        encoding="utf-8",
    )


async def list_source_pages(client: httpx.AsyncClient, headers: dict[str, str]) -> list[dict]:
    response = await client.get("/api/wiki/pages", params={"type": "source", "course": "ada"})
    assert response.status_code == 200, response.text
    return response.json()["items"]


async def test_ingestion_publishes_an_auto_approved_source_page_with_paged_evidence(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    created = (
        await upload_source(
            client,
            headers,
            title="ADA structures",
            kind="slides",
        )
    ).json()
    await run_worker(settings, database, ingest())

    pages = await list_source_pages(client, headers)
    assert len(pages) == 1
    page_id = pages[0]["id"]
    assert page_id == "ada.source.ada-structures"
    assert pages[0]["origin"] == "official"
    assert pages[0]["ai_generated"] is False
    assert pages[0]["status"] == "approved"

    detail = (await client.get(f"/api/wiki/pages/{page_id}")).json()["page"]
    assert detail["title"] == "ADA structures"
    assert detail["status"] == "approved"
    assert detail["origin"] == "official"
    assert detail["ai_generated"] is False
    assert detail["reviewed_by"] == "atlas"
    assert "Une liste chainee stocke des noeuds." in detail["body"]
    assert "La contrainte principale est le temps." in detail["body"]
    assert [item["page"] for item in detail["sources"]] == [1, 2]
    assert detail["frontmatter"]["source_id"] == created["id"]
    assert detail["frontmatter"]["source_version"] == 1
    assert detail["frontmatter"]["source_pages"] == [1, 2]

    evidence = await client.get(f"/api/wiki/pages/{page_id}/evidence")
    assert evidence.status_code == 200, evidence.text
    report = evidence.json()
    assert report["summary"] == {
        "total": 2,
        "resolved": 2,
        "broken": 0,
        "missing_evidence": False,
        "requires_evidence": True,
        "uncited_pages": [],
    }
    first = report["items"][0]
    assert first["resolved"] is True
    assert first["issues"] == []
    assert first["source_id"] == created["id"]
    assert first["page"] == 1
    assert first["quote"] == "Une liste chainee stocke des noeuds."
    assert first["bbox"] == [0.1, 0.2, 0.7, 0.3]
    assert first["citation_anchor"] == (f"/sources/{created['id']}?page=1&bbox=0.1,0.2,0.7,0.3")
    assert first["citation_url"].endswith(first["citation_anchor"])
    assert first["source"]["title"] == "ADA structures"
    assert first["source"]["version"] == 1

    viewed_page = await client.get(f"/api/sources/{created['id']}/pages/1")
    assert viewed_page.status_code == 200
    assert viewed_page.json()["blocks"][0]["bbox"] == [0.1, 0.2, 0.7, 0.3]

    lint = (await client.get("/api/wiki/lint")).json()
    assert not any(
        finding["code"] == "wiki.lint.orphan" and finding["page_id"] == page_id
        for finding in lint["findings"]
    )

    missing_page = await client.get("/api/wiki/pages/ada.concept.missing/evidence")
    assert missing_page.status_code == 404
    assert missing_page.json()["error"]["code"] == "wiki.page_not_found"


async def test_evidence_api_reports_broken_quotes_and_pages(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    await upload_source(client, headers, title="ADA structures")
    await run_worker(settings, database, ingest())

    page = (await list_source_pages(client, headers))[0]
    path = settings.wiki_dir / page["path"]
    frontmatter, body = read_page(path)
    frontmatter["sources"] = [
        {**frontmatter["sources"][0], "quote": "This sentence is absent."},
        {**frontmatter["sources"][1], "page": 99},
    ]
    write_page(path, frontmatter, body)
    assert (await client.post("/api/wiki/reindex", headers=headers)).status_code == 200

    report = (await client.get(f"/api/wiki/pages/{page['id']}/evidence")).json()
    assert report["summary"]["resolved"] == 1
    assert report["summary"]["broken"] == 1
    assert report["summary"]["missing_evidence"] is False
    assert report["summary"]["requires_evidence"] is True
    first, second = report["items"]
    assert first["resolved"] is True
    assert first["citation_anchor"] is not None
    assert [issue["code"] for issue in first["issues"]] == ["evidence.quote_not_found"]
    assert second["resolved"] is False
    assert second["citation_anchor"] is None
    assert [issue["code"] for issue in second["issues"]] == ["evidence.page_not_found"]

    lint = (await client.get("/api/wiki/lint")).json()
    broken = [
        finding
        for finding in lint["findings"]
        if finding["code"] == "wiki.lint.broken_evidence" and finding["page_id"] == page["id"]
    ]
    assert {issue for finding in broken for issue in finding["details"]["issues"]} == {
        "evidence.quote_not_found",
        "evidence.page_not_found",
    }


async def test_external_sources_keep_external_origin(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    await upload_source(
        client,
        headers,
        title="External reference",
        kind="external",
    )
    await run_worker(settings, database, ingest())

    pages = await list_source_pages(client, headers)
    assert len(pages) == 1
    page = (await client.get(f"/api/wiki/pages/{pages[0]['id']}")).json()["page"]
    assert page["origin"] == "external"
    assert page["ai_generated"] is False
    assert page["status"] == "approved"


async def test_personal_and_restricted_sources_are_not_published_to_the_wiki(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    for sensitivity in ("personal", "restricted"):
        response = await upload_source(
            client,
            headers,
            title=f"{sensitivity.title()} source",
            sensitivity=sensitivity,
            data=fixture_bytes("ada_sample.pdf") + sensitivity.encode(),
        )
        assert response.status_code == 201, response.text
        await run_worker(settings, database, ingest())

    assert await list_source_pages(client, headers) == []


async def test_backfill_publishes_ready_sources_without_a_wiki_page(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    await upload_source(client, headers, title="ADA structures")
    await run_worker(settings, database, ingest())

    page = (await list_source_pages(client, headers))[0]
    (settings.wiki_dir / page["path"]).unlink()
    assert (await client.post("/api/wiki/reindex", headers=headers)).status_code == 200
    assert await list_source_pages(client, headers) == []

    async with database.session() as session:
        assert await WikiService(settings).backfill_source_pages(session) == 1

    backfilled = await list_source_pages(client, headers)
    assert [item["id"] for item in backfilled] == [page["id"]]


async def test_wiki_publication_failure_leaves_the_source_ready_and_backfillable(
    client: httpx.AsyncClient, login, settings, database: Database, monkeypatch
) -> None:
    headers = await authenticate(client, login)
    created = (await upload_source(client, headers, title="ADA structures")).json()

    async def fail(*_args, **_kwargs):
        raise RuntimeError("git unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(WikiService, "publish_source", fail)
        await run_worker(settings, database, ingest())

    async with database.session() as session:
        source = await session.get(Source, uuid.UUID(created["id"]))
        job = await session.get(Job, uuid.UUID(created["job"]["id"]))
        assert source is not None and source.status == "ready"
        assert job is not None and job.status == "succeeded"

    assert await list_source_pages(client, headers) == []

    async with database.session() as session:
        assert await WikiService(settings).backfill_source_pages(session) == 1
    assert len(await list_source_pages(client, headers)) == 1


async def test_reingesting_the_same_version_does_not_duplicate_or_rewrite_the_page(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    created = (await upload_source(client, headers, title="ADA structures")).json()
    await run_worker(settings, database, ingest())

    first = (await list_source_pages(client, headers))[0]
    history = (await client.get(f"/api/wiki/pages/{first['id']}/history")).json()["items"]
    assert len(history) == 1

    reingest = await client.post(f"/api/sources/{created['id']}/reingest", headers=headers)
    assert reingest.status_code == 202
    await run_worker(settings, database, ingest())

    pages = await list_source_pages(client, headers)
    assert len(pages) == 1
    assert pages[0]["id"] == first["id"]
    assert pages[0]["path"] == first["path"]

    detail = (await client.get(f"/api/wiki/pages/{first['id']}")).json()["page"]
    assert {item["source_id"] for item in detail["sources"]} == {created["id"]}
    same_history = (await client.get(f"/api/wiki/pages/{first['id']}/history")).json()["items"]
    assert len(same_history) == 1


async def test_a_new_version_relinks_the_source_page_and_keeps_old_evidence_readable(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    first = (await upload_source(client, headers, title="ADA structures")).json()
    await run_worker(settings, database, ingest(source_document("Version un")))

    source_page = (await list_source_pages(client, headers))[0]
    first_detail = (await client.get(f"/api/wiki/pages/{source_page['id']}")).json()["page"]
    assert first_detail["frontmatter"]["source_id"] == first["id"]
    assert first_detail["sources"][0]["source_id"] == first["id"]
    assert "Version un" in first_detail["body"]

    concept_path = settings.wiki_dir / "ada" / "concepts" / "old-citation.md"
    concept_path.parent.mkdir(parents=True, exist_ok=True)
    write_page(
        concept_path,
        {
            "schema": "atlas/wiki/v1",
            "id": "ada.concept.old-citation",
            "course": "ada",
            "type": "concept",
            "title": "Old citation",
            "origin": "official",
            "ai_generated": True,
            "status": "draft",
            "reviewed_by": None,
            "reviewed_at": None,
            "sources": [
                {
                    "source_id": first["id"],
                    "page": 1,
                    "quote": "Version un",
                    "bbox": [0.1, 0.2, 0.7, 0.3],
                }
            ],
            "concepts": [],
            "tags": [],
        },
        "Cites the first version.",
    )
    assert (await client.post("/api/wiki/reindex", headers=headers)).status_code == 200

    old_evidence = (await client.get("/api/wiki/pages/ada.concept.old-citation/evidence")).json()
    assert old_evidence["items"][0]["resolved"] is True

    replacement = fixture_bytes("ada_sample.pdf") + b"\n% revision 2\n"
    second = await client.post(
        f"/api/sources/{first['id']}/versions",
        files={"file": ("ada_sample.pdf", replacement, "application/pdf")},
        headers=headers,
    )
    assert second.status_code == 201
    second_body = second.json()
    assert second_body["version"] == 2
    await run_worker(settings, database, ingest(source_document("Version deux")))

    updated = (await client.get(f"/api/wiki/pages/{source_page['id']}")).json()["page"]
    assert updated["path"] == source_page["path"]
    assert updated["frontmatter"]["source_id"] == second_body["id"]
    assert updated["frontmatter"]["source_version"] == 2
    assert {item["source_id"] for item in updated["sources"]} == {second_body["id"]}
    assert "Version deux" in updated["body"]
    listed = await list_source_pages(client, headers)
    assert len(listed) == 1
    assert listed[0]["id"] == source_page["id"]
    assert listed[0]["path"] == source_page["path"]

    old_detail = (await client.get("/api/wiki/pages/ada.concept.old-citation/evidence")).json()
    assert old_detail["summary"]["resolved"] == 1
    item = old_detail["items"][0]
    assert item["source_id"] == first["id"]
    assert item["source"]["status"] == "superseded"
    assert item["citation_anchor"] == (f"/sources/{first['id']}?page=1&bbox=0.1,0.2,0.7,0.3")
    assert (await client.get(f"/api/sources/{first['id']}/pages/1")).status_code == 200


async def test_trash_withdraws_generated_wiki_page_and_restore_republishes_same_identity(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    created = (await upload_source(client, headers, title="ADA structures")).json()
    await run_worker(settings, database, ingest())

    pages = await list_source_pages(client, headers)
    assert len(pages) == 1
    page = pages[0]
    page_path = settings.wiki_dir / page["path"]
    assert page_path.is_file()
    detail = (await client.get(f"/api/wiki/pages/{page['id']}")).json()["page"]
    original_body = detail["body"]
    original_history = (await client.get(f"/api/wiki/pages/{page['id']}/history")).json()["items"]
    assert original_history
    first_commit = original_history[-1]["commit"]

    trashed = await client.post(f"/api/sources/{created['id']}/trash", headers=headers)
    assert trashed.status_code == 200, trashed.text
    assert trashed.json()["trashed_at"] is not None

    # Existing citation URLs still resolve while the document is in Trash.
    assert (await client.get(f"/api/sources/{created['id']}")).status_code == 200
    assert (await client.get(f"/api/sources/{created['id']}/pages/1")).status_code == 200

    assert await list_source_pages(client, headers) == []
    hidden_page = await client.get(f"/api/wiki/pages/{page['id']}")
    assert hidden_page.status_code == 404
    assert hidden_page.json()["error"]["code"] == "wiki.page_not_found"
    searched = await client.get("/api/wiki/pages", params={"q": "structures", "course": "ada"})
    assert searched.status_code == 200
    assert all(item["id"] != page["id"] for item in searched.json()["items"])
    lint = (await client.get("/api/wiki/lint")).json()
    assert all(finding["page_id"] != page["id"] for finding in lint["findings"])
    assert (await client.get(f"/api/wiki/pages/{page['id']}/evidence")).status_code == 404

    # Withdrawal preserves the Markdown, page identity, evidence, and Git history.
    frontmatter, body = read_page(page_path)
    assert frontmatter["status"] == "withdrawn"
    assert body.strip() == original_body.strip()
    assert frontmatter["id"] == page["id"]
    history = (await client.get(f"/api/wiki/pages/{page['id']}/history")).json()["items"]
    assert len(history) == len(original_history) + 1
    assert history[0]["action"] == "withdraw"
    assert history[-1]["commit"] == first_commit

    restored = await client.post(f"/api/sources/{created['id']}/restore", headers=headers)
    assert restored.status_code == 200, restored.text
    assert restored.json()["trashed_at"] is None
    republished = await list_source_pages(client, headers)
    assert len(republished) == 1
    assert republished[0]["id"] == page["id"]
    assert republished[0]["path"] == page["path"]

    detail = (await client.get(f"/api/wiki/pages/{page['id']}")).json()["page"]
    assert detail["status"] == "approved"
    assert detail["body"] == original_body
    assert detail["frontmatter"]["source_id"] == created["id"]
    frontmatter, body = read_page(page_path)
    assert frontmatter["status"] == "approved"
    assert body.strip() == original_body.strip()
    restored_history = (await client.get(f"/api/wiki/pages/{page['id']}/history")).json()["items"]
    assert restored_history[-1]["commit"] == first_commit
    assert any(item["action"] == "withdraw" for item in restored_history)


async def test_reindex_withdraws_trashed_pages_and_backfill_skips_trashed_sources(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    created = (await upload_source(client, headers, title="ADA structures")).json()
    await run_worker(settings, database, ingest())
    page = (await list_source_pages(client, headers))[0]

    async with database.session() as session:
        source = await session.get(Source, uuid.UUID(created["id"]))
        assert source is not None
        source.trashed_at = datetime.now(UTC)
        await session.commit()

    assert (await client.post("/api/wiki/reindex", headers=headers)).status_code == 200
    assert await list_source_pages(client, headers) == []
    frontmatter, _ = read_page(settings.wiki_dir / page["path"])
    assert frontmatter["status"] == "withdrawn"
    assert (await client.get(f"/api/wiki/pages/{page['id']}")).status_code == 404

    second = (
        await upload_source(
            client,
            headers,
            title="ADA second",
            data=fixture_bytes("ada_sample.pdf") + b"\n% second\n",
        )
    ).json()
    await run_worker(settings, database, ingest())
    second_page = (await list_source_pages(client, headers))[0]
    (settings.wiki_dir / second_page["path"]).unlink()
    assert (await client.post("/api/wiki/reindex", headers=headers)).status_code == 200
    assert await list_source_pages(client, headers) == []
    async with database.session() as session:
        source = await session.get(Source, uuid.UUID(second["id"]))
        assert source is not None
        source.trashed_at = datetime.now(UTC)
        await session.commit()

    async with database.session() as session:
        assert await WikiService(settings).backfill_source_pages(session) == 0
    assert await list_source_pages(client, headers) == []
    assert not (settings.wiki_dir / second_page["path"]).exists()


async def test_trash_succeeds_when_wiki_withdrawal_fails_and_reindex_recovers(
    client: httpx.AsyncClient, login, settings, database: Database, monkeypatch
) -> None:
    headers = await authenticate(client, login)
    created = (await upload_source(client, headers, title="ADA structures")).json()
    await run_worker(settings, database, ingest())
    page = (await list_source_pages(client, headers))[0]

    async def fail(*_args, **_kwargs):
        raise RuntimeError("git unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(WikiService, "withdraw_source_page", fail)
        trashed = await client.post(f"/api/sources/{created['id']}/trash", headers=headers)

    assert trashed.status_code == 200, trashed.text
    assert trashed.json()["trashed_at"] is not None
    assert (await client.get("/api/sources")).json()["items"] == []

    assert (await client.post("/api/wiki/reindex", headers=headers)).status_code == 200
    assert await list_source_pages(client, headers) == []
    frontmatter, _ = read_page(settings.wiki_dir / page["path"])
    assert frontmatter["status"] == "withdrawn"


async def test_restore_keeps_source_active_when_republish_fails_and_reingest_recovers(
    client: httpx.AsyncClient, login, settings, database: Database, monkeypatch
) -> None:
    headers = await authenticate(client, login)
    created = (await upload_source(client, headers, title="ADA structures")).json()
    await run_worker(settings, database, ingest())
    page = (await list_source_pages(client, headers))[0]
    trashed = await client.post(f"/api/sources/{created['id']}/trash", headers=headers)
    assert trashed.status_code == 200

    async def fail(*_args, **_kwargs):
        raise RuntimeError("git unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(WikiService, "upsert_source_page", fail)
        restored = await client.post(f"/api/sources/{created['id']}/restore", headers=headers)

    assert restored.status_code == 200, restored.text
    assert restored.json()["trashed_at"] is None
    assert (await client.get("/api/sources")).json()["items"][0]["id"] == created["id"]
    assert await list_source_pages(client, headers) == []
    frontmatter, _ = read_page(settings.wiki_dir / page["path"])
    assert frontmatter["status"] == "withdrawn"

    reingest = await client.post(f"/api/sources/{created['id']}/reingest", headers=headers)
    assert reingest.status_code == 202
    await run_worker(settings, database, ingest())
    republished = await list_source_pages(client, headers)
    assert len(republished) == 1
    assert republished[0]["id"] == page["id"]
    assert republished[0]["path"] == page["path"]


async def test_lint_flags_missing_broken_and_uncited_source_page_evidence(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    await upload_source(client, headers, title="ADA structures")
    await run_worker(settings, database, ingest())

    page = (await list_source_pages(client, headers))[0]
    path = settings.wiki_dir / page["path"]
    frontmatter, body = read_page(path)
    assert len(frontmatter["sources"]) == 2

    broken_evidence = dict(frontmatter["sources"][1])
    del frontmatter["sources"][1]
    write_page(path, frontmatter, body)
    assert (await client.post("/api/wiki/reindex", headers=headers)).status_code == 200
    lint = (await client.get("/api/wiki/lint")).json()
    uncited = [
        finding
        for finding in lint["findings"]
        if finding["code"] == "wiki.lint.uncited_evidence" and finding["page_id"] == page["id"]
    ]
    assert uncited
    assert uncited[0]["details"]["pages"] == [2]

    broken_evidence["source_id"] = str(uuid.uuid4())
    frontmatter["sources"].append(broken_evidence)
    write_page(path, frontmatter, body)
    assert (await client.post("/api/wiki/reindex", headers=headers)).status_code == 200
    lint = (await client.get("/api/wiki/lint")).json()
    broken = [
        finding
        for finding in lint["findings"]
        if finding["code"] == "wiki.lint.broken_evidence" and finding["page_id"] == page["id"]
    ]
    assert broken
    assert "evidence.source_not_found" in broken[0]["details"]["issues"]

    frontmatter["sources"] = []
    write_page(path, frontmatter, body)
    assert (await client.post("/api/wiki/reindex", headers=headers)).status_code == 200
    lint = (await client.get("/api/wiki/lint")).json()
    missing = [
        finding
        for finding in lint["findings"]
        if finding["code"] == "wiki.lint.missing_evidence" and finding["page_id"] == page["id"]
    ]
    assert missing
    evidence = (await client.get(f"/api/wiki/pages/{page['id']}/evidence")).json()
    assert evidence["summary"]["missing_evidence"] is True
    assert evidence["summary"]["uncited_pages"] == [1, 2]
