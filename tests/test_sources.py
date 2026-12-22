from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx
from sqlalchemy import select

from atlas.db import Database
from atlas.models import AuditLog, Job, Source
from atlas.worker import Worker
from tests.fakes import FakeConverter

FIXTURES = Path(__file__).parent / "fixtures"


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def fixture_mime(name: str) -> str:
    return {
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        ".md": "text/markdown",
        ".png": "image/png",
    }.get(Path(name).suffix.lower(), "application/octet-stream")


async def authenticate(client: httpx.AsyncClient, login) -> dict[str, str]:
    response = await login(client)
    assert response.status_code == 200
    token = client.cookies.get("atlas_csrf")
    assert token
    return {"X-CSRF-Token": token}


async def upload_source(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    *,
    filename: str = "ada_sample.pdf",
    data: bytes | None = None,
    title: str = "ADA — jeu de diapositives",
    course: str = "ada",
    kind: str = "slides",
    sensitivity: str = "course",
) -> httpx.Response:
    return await client.post(
        "/api/sources",
        data={
            "title": title,
            "course": course,
            "kind": kind,
            "sensitivity": sensitivity,
        },
        files={
            "file": (
                filename,
                data if data is not None else fixture_bytes(filename),
                fixture_mime(filename),
            )
        },
        headers=headers,
    )


async def test_upload_records_the_hash_and_detects_duplicates(
    client: httpx.AsyncClient, login
) -> None:
    headers = await authenticate(client, login)

    response = await upload_source(client, headers)
    assert response.status_code == 201
    body = response.json()
    source_id = body["id"]
    assert body["course"] == "ada"
    assert body["kind"] == "slides"
    assert body["sensitivity"] == "course"
    assert body["title"] == "ADA — jeu de diapositives"
    assert body["version"] == 1
    assert body["sha256"] == hashlib.sha256(fixture_bytes("ada_sample.pdf")).hexdigest()
    assert body["status"] == "queued"
    assert body["job"]["status"] == "queued"
    assert body["job"]["progress"] == 0
    assert body["pages"] == []

    duplicate = await upload_source(client, headers)
    assert duplicate.status_code == 409
    error = duplicate.json()["error"]
    assert error["code"] == "source.duplicate"
    assert error["details"]["existing_source_id"] == source_id

    listing = await client.get("/api/sources")
    assert listing.status_code == 200
    assert [item["id"] for item in listing.json()["items"]] == [source_id]


async def test_upload_ignores_trashed_sources_for_duplicate_detection(
    client: httpx.AsyncClient, login
) -> None:
    headers = await authenticate(client, login)
    original = (await upload_source(client, headers, title="Trashed original")).json()

    trashed = await client.post(f"/api/sources/{original['id']}/trash", headers=headers)
    assert trashed.status_code == 200, trashed.text

    replacement = await upload_source(client, headers, title="Reimported file")
    assert replacement.status_code == 201, replacement.text
    body = replacement.json()
    assert body["id"] != original["id"]
    assert body["document_id"] != original["document_id"]
    assert body["version"] == 1
    assert body["trashed_at"] is None
    assert body["status"] == "queued"

    listing = await client.get("/api/sources")
    assert [item["id"] for item in listing.json()["items"]] == [body["id"]]
    trash_listing = await client.get("/api/sources", params={"view": "trash"})
    assert [item["id"] for item in trash_listing.json()["items"]] == [original["id"]]


async def test_upload_rejects_bad_files_and_metadata(client: httpx.AsyncClient, login) -> None:
    headers = await authenticate(client, login)

    unsupported = await upload_source(client, headers, filename="notes.exe", data=b"MZ")
    assert unsupported.status_code == 415
    assert unsupported.json()["error"]["code"] == "source.unsupported_type"
    assert ".md" in unsupported.json()["error"]["details"]["supported_extensions"]

    empty = await upload_source(client, headers, filename="empty.pdf", data=b"")
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "source.empty"

    bad_course = await upload_source(client, headers, course="biology")
    assert bad_course.status_code == 422


async def test_upload_accepts_pdf_docx_pptx_markdown_and_image(
    client: httpx.AsyncClient, login
) -> None:
    headers = await authenticate(client, login)
    expected_formats = {
        "ada_sample.pdf": "pdf",
        "ada_td.docx": "docx",
        "ada_slides.pptx": "pptx",
        "ada_notes.md": "md",
        "ada_scan.png": "image",
    }

    for filename, expected_format in expected_formats.items():
        response = await upload_source(
            client,
            headers,
            filename=filename,
            title=f"Fixture {filename}",
        )
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["filename"] == filename
        assert body["media_type"] == fixture_mime(filename)
        assert body["format"] == expected_format
        assert body["sha256"] == hashlib.sha256(fixture_bytes(filename)).hexdigest()

    listed = (await client.get("/api/sources")).json()["items"]
    assert {item["format"] for item in listed} == {"pdf", "docx", "pptx", "md", "image"}


async def test_upload_derives_format_for_every_supported_image_type(
    client: httpx.AsyncClient, login
) -> None:
    headers = await authenticate(client, login)
    cases = {
        "scan.png": "image/png",
        "scan.jpg": "image/jpeg",
        "scan.webp": "image/webp",
        "scan.tiff": "image/tiff",
        "scan.bmp": "image/bmp",
    }

    for filename, media_type in cases.items():
        response = await upload_source(
            client,
            headers,
            filename=filename,
            data=fixture_bytes("ada_scan.png") + f"\n{filename}\n".encode(),
            title=f"Fixture {filename}",
        )
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["media_type"] == media_type
        assert body["format"] == "image"


async def test_unknown_media_type_falls_back_to_other(
    client: httpx.AsyncClient, login, database: Database
) -> None:
    from atlas.models import Source

    await authenticate(client, login)
    source_id = uuid.uuid4()
    async with database.session() as session:
        session.add(
            Source(
                id=source_id,
                document_id=uuid.uuid4(),
                course="ada",
                kind="external",
                sensitivity="course",
                title="Unknown format",
                filename="reference.bin",
                media_type="application/octet-stream",
                sha256="b" * 64,
                size_bytes=12,
                version=1,
                status="ready",
                storage_path="files/reference.bin",
            )
        )
        await session.commit()

    detail = await client.get(f"/api/sources/{source_id}")
    assert detail.status_code == 200
    assert detail.json()["format"] == "other"

    listing = await client.get("/api/sources")
    assert listing.status_code == 200
    assert listing.json()["items"][0]["format"] == "other"


async def test_worker_ingests_a_source_and_exposes_pages_for_citation(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    from atlas.conversion import ConvertedBlock, ConvertedDocument, ConvertedPage

    headers = await authenticate(client, login)
    created = (await upload_source(client, headers)).json()
    source_id = created["id"]

    converter = FakeConverter(
        ConvertedDocument(
            pages=[
                ConvertedPage(
                    page_number=1,
                    markdown="# ADA: Complexité\n\nUne liste chainee.",
                    text="ADA: Complexité\nUne liste chainee.",
                    width=595.0,
                    height=842.0,
                    blocks=[
                        ConvertedBlock(
                            kind="text",
                            text="Une liste chainee.",
                            markdown="Une liste chainee.",
                            bbox=[0.1, 0.2, 0.6, 0.3],
                        )
                    ],
                ),
                ConvertedPage(
                    page_number=2,
                    markdown="# ADA: Récursion",
                    text="Une fonction recursive s appelle elle-meme.",
                    width=595.0,
                    height=842.0,
                    blocks=[
                        ConvertedBlock(
                            kind="formula",
                            text="f(n) = n * f(n - 1)",
                            markdown="$$f(n) = n * f(n - 1)$$",
                            bbox=[0.1, 0.4, 0.5, 0.5],
                        )
                    ],
                ),
            ]
        )
    )
    worker = Worker(settings, database, worker_id="ingestion-test", converter=converter)
    assert await worker.run_once() is True

    detail = await client.get(f"/api/sources/{source_id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["status"] == "ready"
    assert body["page_count"] == 2
    assert body["job"]["status"] == "succeeded"
    assert body["job"]["progress"] == 100
    assert [page["page_number"] for page in body["pages"]] == [1, 2]
    assert body["pages"][0]["engine"] == "docling"

    pages = (await client.get(f"/api/sources/{source_id}/pages")).json()["items"]
    assert pages[0]["blocks"][0]["bbox"] == [0.1, 0.2, 0.6, 0.3]
    assert pages[1]["blocks"][0]["kind"] == "formula"

    page = await client.get(f"/api/sources/{source_id}/pages/2")
    assert page.status_code == 200
    assert "recursive" in page.json()["text"]

    missing = await client.get(f"/api/sources/{source_id}/pages/99")
    assert missing.status_code == 404

    jobs = await client.get("/api/system/jobs")
    assert jobs.status_code == 200
    assert jobs.json()["items"][0]["id"] == body["job"]["id"]
    assert jobs.json()["items"][0]["progress"] == 100


async def test_retry_reuses_the_stored_file_without_reupload(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    from atlas.conversion import ConvertedBlock, ConvertedDocument, ConvertedPage

    headers = await authenticate(client, login)
    created = (await upload_source(client, headers)).json()
    source_id = created["id"]

    converter = FakeConverter(error=RuntimeError("Docling a échoué"))
    worker = Worker(settings, database, worker_id="ingestion-test", converter=converter)
    assert await worker.run_once() is True

    failed = (await client.get(f"/api/sources/{source_id}")).json()
    assert failed["status"] == "failed"
    assert failed["job"]["status"] == "queued"
    assert "Docling a échoué" in failed["job"]["last_error"]

    async with database.session() as session:
        stored = await session.get(Job, failed["job"]["id"])
        assert stored is not None
        stored.run_after = stored.created_at
        await session.commit()

    retry = await client.post(f"/api/sources/{source_id}/reingest", headers=headers)
    assert retry.status_code == 202
    retried = retry.json()
    assert retried["status"] == "queued"
    assert retried["job"]["status"] == "queued"
    assert retried["job"]["id"] != failed["job"]["id"]

    converter.error = None
    converter.document = ConvertedDocument(
        pages=[
            ConvertedPage(
                page_number=1,
                markdown="Une liste chainee.",
                text="Une liste chainee.",
                width=595.0,
                height=842.0,
                blocks=[
                    ConvertedBlock(
                        kind="text",
                        text="Une liste chainee.",
                        markdown="Une liste chainee.",
                        bbox=[0.1, 0.2, 0.6, 0.3],
                    )
                ],
            )
        ]
    )
    assert await worker.run_once() is True

    ready = (await client.get(f"/api/sources/{source_id}")).json()
    assert ready["status"] == "ready"
    assert ready["job"]["status"] == "succeeded"
    assert converter.calls[-1].is_file()
    assert converter.calls[-1].read_bytes() == fixture_bytes("ada_sample.pdf")


async def test_replacement_creates_a_version_and_trash_restore_keeps_old_evidence(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    from atlas.conversion import ConvertedBlock, ConvertedDocument, ConvertedPage

    headers = await authenticate(client, login)
    first = (await upload_source(client, headers)).json()

    converter = FakeConverter(
        ConvertedDocument(
            pages=[
                ConvertedPage(
                    page_number=1,
                    markdown="Version un",
                    text="Version un",
                    width=595.0,
                    height=842.0,
                    blocks=[
                        ConvertedBlock(
                            kind="text",
                            text="Version un",
                            markdown="Version un",
                            bbox=[0.1, 0.1, 0.5, 0.2],
                        )
                    ],
                )
            ]
        )
    )
    worker = Worker(settings, database, worker_id="ingestion-test", converter=converter)
    assert await worker.run_once() is True

    replacement_bytes = fixture_bytes("ada_sample.pdf") + b"\n% revision 2\n"
    second = await client.post(
        f"/api/sources/{first['id']}/versions",
        files={"file": ("ada_sample.pdf", replacement_bytes, "application/pdf")},
        headers=headers,
    )
    assert second.status_code == 201
    second_body = second.json()
    assert second_body["id"] != first["id"]
    assert second_body["document_id"] == first["document_id"]
    assert second_body["version"] == 2
    assert second_body["sha256"] == hashlib.sha256(replacement_bytes).hexdigest()

    duplicate = await client.post(
        f"/api/sources/{first['id']}/versions",
        files={"file": ("ada_sample.pdf", replacement_bytes, "application/pdf")},
        headers=headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "source.duplicate"

    assert await worker.run_once() is True

    current = (await client.get(f"/api/sources/{second_body['id']}")).json()
    assert current["status"] == "ready"
    old = (await client.get(f"/api/sources/{first['id']}")).json()
    assert old["status"] == "superseded"
    assert (await client.get(f"/api/sources/{first['id']}/pages/1")).status_code == 200

    listed = (await client.get("/api/sources")).json()["items"]
    assert [item["id"] for item in listed] == [second_body["id"]]

    # Trash acts on the whole document even when addressed through an old version.
    trashed = await client.post(f"/api/sources/{first['id']}/trash", headers=headers)
    assert trashed.status_code == 200
    assert trashed.json()["trashed_at"] is not None
    assert trashed.json()["status"] == "superseded"

    assert (await client.get("/api/sources")).json()["items"] == []
    hidden = (await client.get("/api/sources", params={"view": "trash"})).json()["items"]
    assert [item["id"] for item in hidden] == [second_body["id"]]
    assert hidden[0]["trashed_at"] is not None
    assert hidden[0]["status"] == "ready"

    # Old citations still resolve, even after the whole document is trashed.
    for source_id in (first["id"], second_body["id"]):
        detail = await client.get(f"/api/sources/{source_id}")
        assert detail.status_code == 200
        assert detail.json()["trashed_at"] is not None
        assert (await client.get(f"/api/sources/{source_id}/pages/1")).status_code == 200

    restored = await client.post(f"/api/sources/{second_body['id']}/restore", headers=headers)
    assert restored.status_code == 200
    assert restored.json()["trashed_at"] is None
    assert restored.json()["status"] == "ready"

    restored_old = (await client.get(f"/api/sources/{first['id']}")).json()
    assert restored_old["trashed_at"] is None
    assert restored_old["status"] == "superseded"

    listed = (await client.get("/api/sources")).json()["items"]
    assert [item["id"] for item in listed] == [second_body["id"]]
    assert (await client.get("/api/sources", params={"view": "trash"})).json()["items"] == []
    assert (await client.get("/api/sources", params={"view": "active"})).json()["items"] == listed


async def test_trash_cancels_active_jobs_and_restore_requeues_per_version_state(
    client: httpx.AsyncClient, login, database: Database
) -> None:
    headers = await authenticate(client, login)
    queued = (
        await upload_source(
            client,
            headers,
            title="Queued document",
            data=fixture_bytes("ada_sample.pdf") + b"\n% queued\n",
        )
    ).json()
    running = (
        await upload_source(
            client,
            headers,
            title="Running document",
            data=fixture_bytes("ada_sample.pdf") + b"\n% running\n",
        )
    ).json()
    failed = (
        await upload_source(
            client,
            headers,
            title="Failed document",
            data=fixture_bytes("ada_sample.pdf") + b"\n% failed\n",
        )
    ).json()

    async with database.session() as session:
        running_job = await session.get(Job, uuid.UUID(running["job"]["id"]))
        assert running_job is not None
        running_job.status = "running"
        running_job.stage = "converting"
        running_source = await session.get(Source, uuid.UUID(running["id"]))
        assert running_source is not None
        running_source.status = "processing"

        failed_job = await session.get(Job, uuid.UUID(failed["job"]["id"]))
        assert failed_job is not None
        failed_job.status = "failed"
        failed_job.finished_at = datetime.now(UTC)
        failed_source = await session.get(Source, uuid.UUID(failed["id"]))
        assert failed_source is not None
        failed_source.status = "failed"
        await session.commit()

    trash_queued = await client.post(f"/api/sources/{queued['id']}/trash", headers=headers)
    assert trash_queued.status_code == 200, trash_queued.text
    assert trash_queued.json()["trashed_at"] is not None
    assert trash_queued.json()["status"] == "queued"
    assert trash_queued.json()["job"]["status"] == "cancelled"
    assert trash_queued.json()["job"]["stage"] == "cancelled"

    trash_running = await client.post(f"/api/sources/{running['id']}/trash", headers=headers)
    assert trash_running.status_code == 200, trash_running.text
    assert trash_running.json()["status"] == "processing"
    assert trash_running.json()["job"]["status"] == "cancelled"

    trash_failed = await client.post(f"/api/sources/{failed['id']}/trash", headers=headers)
    assert trash_failed.status_code == 200, trash_failed.text
    assert trash_failed.json()["status"] == "failed"
    assert trash_failed.json()["job"]["status"] == "failed"

    assert (await client.get("/api/sources")).json()["items"] == []
    trashed = (await client.get("/api/sources", params={"view": "trash"})).json()["items"]
    assert {item["id"] for item in trashed} == {queued["id"], running["id"], failed["id"]}

    # Mutating a trashed document is rejected with a stable conflict error.
    upload_version = await client.post(
        f"/api/sources/{queued['id']}/versions",
        files={
            "file": (
                "ada_sample.pdf",
                fixture_bytes("ada_sample.pdf") + b"\n% new version\n",
                "application/pdf",
            )
        },
        headers=headers,
    )
    assert upload_version.status_code == 409
    assert upload_version.json()["error"]["code"] == "source.trashed"

    for source in (queued, running, failed):
        reingest = await client.post(f"/api/sources/{source['id']}/reingest", headers=headers)
        assert reingest.status_code == 409
        assert reingest.json()["error"]["code"] == "source.trashed"

    restored_queued = await client.post(f"/api/sources/{queued['id']}/restore", headers=headers)
    assert restored_queued.status_code == 200, restored_queued.text
    body = restored_queued.json()
    assert body["trashed_at"] is None
    assert body["status"] == "queued"
    assert body["job"]["id"] != queued["job"]["id"]
    assert body["job"]["status"] == "queued"

    restored_running = await client.post(f"/api/sources/{running['id']}/restore", headers=headers)
    assert restored_running.status_code == 200, restored_running.text
    body = restored_running.json()
    assert body["trashed_at"] is None
    assert body["status"] == "queued"
    assert body["job"]["id"] != running["job"]["id"]
    assert body["job"]["status"] == "queued"

    restored_failed = await client.post(f"/api/sources/{failed['id']}/restore", headers=headers)
    assert restored_failed.status_code == 200, restored_failed.text
    body = restored_failed.json()
    assert body["trashed_at"] is None
    assert body["status"] == "failed"
    assert body["job"]["id"] != failed["job"]["id"]
    assert body["job"]["status"] == "queued"

    async with database.session() as session:
        old_queued_job = await session.get(Job, uuid.UUID(queued["job"]["id"]))
        old_running_job = await session.get(Job, uuid.UUID(running["job"]["id"]))
        old_failed_job = await session.get(Job, uuid.UUID(failed["job"]["id"]))
        assert old_queued_job is not None and old_queued_job.status == "cancelled"
        assert old_running_job is not None and old_running_job.status == "cancelled"
        assert old_failed_job is not None and old_failed_job.status == "failed"


async def test_trash_restore_are_audited_idempotent_and_protected_by_session_and_csrf(
    app, client: httpx.AsyncClient, login, database: Database
) -> None:
    headers = await authenticate(client, login)
    created = (await upload_source(client, headers, title="Audited document")).json()

    missing_csrf = await client.post(f"/api/sources/{created['id']}/trash")
    assert missing_csrf.status_code == 403
    assert missing_csrf.json()["error"]["code"] == "auth.csrf_invalid"

    wrong_csrf = await client.post(
        f"/api/sources/{created['id']}/trash",
        headers={"X-CSRF-Token": f"{headers['X-CSRF-Token']}-wrong"},
    )
    assert wrong_csrf.status_code == 403
    assert wrong_csrf.json()["error"]["code"] == "auth.csrf_invalid"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as anonymous:
        anonymous_token = (await anonymous.get("/api/auth/csrf")).json()["csrf_token"]
        anonymous_headers = {"X-CSRF-Token": anonymous_token}
        for action in ("trash", "restore"):
            response = await anonymous.post(
                f"/api/sources/{created['id']}/{action}",
                headers=anonymous_headers,
            )
            assert response.status_code == 401
            assert response.json()["error"]["code"] == "auth.unauthenticated"

    trashed = await client.post(f"/api/sources/{created['id']}/trash", headers=headers)
    assert trashed.status_code == 200, trashed.text
    repeated = await client.post(f"/api/sources/{created['id']}/trash", headers=headers)
    assert repeated.status_code == 200
    assert repeated.json()["trashed_at"] == trashed.json()["trashed_at"]

    trash_audit = await client.get(
        "/api/system/audit", params={"action": "source.trash"}, headers=headers
    )
    assert trash_audit.status_code == 200, trash_audit.text
    trash_rows = trash_audit.json()["items"]
    assert len(trash_rows) == 1
    assert trash_rows[0]["actor"] == "student"
    assert trash_rows[0]["target_type"] == "source"
    assert trash_rows[0]["target_id"] == created["id"]
    assert trash_rows[0]["details"]["document_id"] == created["document_id"]
    assert trash_rows[0]["details"]["versions"][0]["source_id"] == created["id"]
    assert trash_rows[0]["details"]["versions"][0]["status"] == "queued"
    assert "requeued_source_ids" not in trash_rows[0]["details"]

    restored = await client.post(f"/api/sources/{created['id']}/restore", headers=headers)
    assert restored.status_code == 200, restored.text
    repeated_restore = await client.post(f"/api/sources/{created['id']}/restore", headers=headers)
    assert repeated_restore.status_code == 200
    assert repeated_restore.json()["trashed_at"] is None

    restore_audit = await client.get(
        "/api/system/audit", params={"action": "source.restore"}, headers=headers
    )
    assert restore_audit.status_code == 200, restore_audit.text
    restore_rows = restore_audit.json()["items"]
    assert len(restore_rows) == 1
    assert restore_rows[0]["actor"] == "student"
    assert restore_rows[0]["target_type"] == "source"
    assert restore_rows[0]["target_id"] == created["id"]
    assert restore_rows[0]["details"]["requeued_source_ids"] == [created["id"]]
    assert restore_rows[0]["details"]["versions"][0]["status"] == "queued"

    async with database.session() as session:
        rows = list(
            await session.scalars(
                select(AuditLog).where(AuditLog.action.in_(("source.trash", "source.restore")))
            )
        )
    assert sorted(row.action for row in rows) == ["source.restore", "source.trash"]
