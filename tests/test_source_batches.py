"""Durable batch source import: API, worker isolation, retry, and sensitivity."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from atlas.conversion import ConvertedBlock, ConvertedDocument, ConvertedPage
from atlas.db import Database
from atlas.embeddings import EmbeddingService
from atlas.llamaparse import LlamaParseClient
from atlas.models import (
    Chunk,
    ChunkEmbedding,
    Job,
    Source,
    SourceBatchItem,
    WikiPage,
)
from atlas.worker import Worker
from tests.conftest import FakeUpstream
from tests.fakes import FakeConverter
from tests.test_ingestion import FakeLlamaParse, low_quality_document, with_llamaparse_key
from tests.test_sources import authenticate, fixture_bytes, fixture_mime, upload_source


def simple_document() -> ConvertedDocument:
    return ConvertedDocument(
        pages=[
            ConvertedPage(
                page_number=1,
                markdown="# Récursion\n\nUne fonction récursive s'appelle elle-même.",
                text="Une fonction récursive s'appelle elle-même jusqu'au cas de base.",
                width=595.0,
                height=842.0,
                blocks=[
                    ConvertedBlock(
                        kind="text",
                        text="Une fonction récursive s'appelle elle-même jusqu'au cas de base.",
                        markdown="Une fonction récursive s'appelle elle-même jusqu'au cas de base.",
                        bbox=[0.1, 0.2, 0.8, 0.3],
                    )
                ],
            )
        ]
    )


class SelectiveConverter:
    def __init__(self, failing_suffix: str | None = None) -> None:
        self.failing_suffix = failing_suffix
        self.calls: list[Path] = []

    async def convert(self, path: Path, progress=None) -> ConvertedDocument:
        self.calls.append(Path(path))
        if progress is not None:
            progress(25, "converting")
        if self.failing_suffix is not None and Path(path).suffix == self.failing_suffix:
            raise RuntimeError("Docling a échoué sur ce fichier")
        return simple_document()


async def upload_batch(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    files: list[tuple[str, bytes]],
    *,
    default_course: str = "ada",
    default_sensitivity: str = "course",
    items: list[dict[str, object]] | None = None,
) -> httpx.Response:
    data: dict[str, str] = {
        "default_course": default_course,
        "default_sensitivity": default_sensitivity,
    }
    if items is not None:
        data["items"] = json.dumps(items)
    multipart = [
        ("files", (filename, payload, fixture_mime(filename))) for filename, payload in files
    ]
    return await client.post("/api/sources/batches", data=data, files=multipart, headers=headers)


async def run_worker_jobs(worker: Worker, limit: int = 20) -> int:
    processed = 0
    while processed < limit and await worker.run_once():
        processed += 1
    return processed


async def test_batch_import_mixed_formats_defaults_overrides_and_metadata(
    client: httpx.AsyncClient, login
) -> None:
    headers = await authenticate(client, login)
    files = [
        ("euler_exam_2026.pdf", fixture_bytes("ada_sample.pdf") + b"\n% euler exam\n"),
        ("ada_td.docx", fixture_bytes("ada_td.docx")),
        ("turing_notes.pptx", fixture_bytes("ada_slides.pptx")),
        ("ada_notes.md", fixture_bytes("ada_notes.md")),
        ("ada_scan.png", fixture_bytes("ada_scan.png")),
    ]
    items = [
        {"course": "euler"},
        {"title": "Feuille TD personnalisée", "sensitivity": "personal"},
        {},
        {},
        {"kind": "external"},
    ]

    response = await upload_batch(client, headers, files, items=items)
    assert response.status_code == 201, response.text
    batch = response.json()
    assert batch["default_course"] == "ada"
    assert batch["default_sensitivity"] == "course"
    assert batch["total_count"] == 5
    assert batch["ready_count"] == 0
    assert batch["failed_count"] == 0
    assert batch["in_flight_count"] == 5
    assert batch["status"] == "queued"
    assert batch["completed"] is False
    assert batch["draft_prompt"] is None

    by_filename = {item["filename"]: item for item in batch["items"]}
    expected = {
        "euler_exam_2026.pdf": {
            "title": "Euler exam 2026",
            "course": "euler",
            "kind": "exam",
            "sensitivity": "course",
            "format": "pdf",
        },
        "ada_td.docx": {
            "title": "Feuille TD personnalisée",
            "course": "ada",
            "kind": "td",
            "sensitivity": "personal",
            "format": "docx",
        },
        "turing_notes.pptx": {
            "title": "Turing notes",
            "course": "ada",
            "kind": "notes",
            "sensitivity": "course",
            "format": "pptx",
        },
        "ada_notes.md": {
            "title": "Ada notes",
            "course": "ada",
            "kind": "notes",
            "sensitivity": "course",
            "format": "md",
        },
        "ada_scan.png": {
            "title": "Ada scan",
            "course": "ada",
            "kind": "external",
            "sensitivity": "course",
            "format": "image",
        },
    }
    for filename, fields in expected.items():
        item = by_filename[filename]
        for field, value in fields.items():
            assert item[field] == value, (filename, field)
        assert item["state"] == "queued"
        assert item["retryable"] is False
        assert item["error"] is None
        assert item["source_id"] is not None
        assert item["source"]["title"] == fields["title"]
        assert item["source"]["course"] == fields["course"]
        assert item["source"]["kind"] == fields["kind"]
        assert item["source"]["sensitivity"] == fields["sensitivity"]

    listed = await client.get("/api/sources")
    assert listed.status_code == 200
    assert len(listed.json()["items"]) == 5

    # The batch is durable and readable again through detail and list endpoints.
    detail = await client.get(f"/api/sources/batches/{batch['id']}")
    assert detail.status_code == 200
    assert detail.json()["id"] == batch["id"]
    batches = await client.get("/api/sources/batches")
    assert batches.status_code == 200
    assert [item["id"] for item in batches.json()["items"]] == [batch["id"]]


async def test_batch_import_isolates_empty_unsupported_oversized_and_invalid_rows(
    client: httpx.AsyncClient,
    login,
    settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ingestion_max_upload_bytes", 64)
    headers = await authenticate(client, login)
    files = [
        ("valid.pdf", b"%PDF-1.4 small"),
        ("empty.pdf", b""),
        ("notes.exe", b"MZ executable"),
        ("big.pdf", b"x" * 100),
        ("badcourse.pdf", b"%PDF-1.4 bad course"),
        ("badsensitivity.pdf", b"%PDF-1.4 bad sensitivity"),
        ("badkind.pdf", b"%PDF-1.4 bad kind"),
    ]
    items = [
        {},
        {},
        {},
        {},
        {"course": "biology"},
        {"sensitivity": "secret"},
        {"kind": "flashcards"},
    ]

    response = await upload_batch(client, headers, files, items=items)
    assert response.status_code == 201, response.text
    batch = response.json()
    assert batch["total_count"] == 7
    assert batch["failed_count"] == 6
    assert batch["in_flight_count"] == 1
    assert batch["status"] == "queued"
    assert batch["completed"] is False

    items_by_filename = {item["filename"]: item for item in batch["items"]}
    assert items_by_filename["valid.pdf"]["source_id"] is not None
    assert items_by_filename["valid.pdf"]["error"] is None

    empty = items_by_filename["empty.pdf"]
    assert empty["source_id"] is None
    assert empty["state"] == "failed"
    assert empty["error"]["code"] == "source.empty"

    unsupported = items_by_filename["notes.exe"]
    assert unsupported["error"]["code"] == "source.unsupported_type"
    assert unsupported["source_id"] is None

    oversized = items_by_filename["big.pdf"]
    assert oversized["error"]["code"] == "source.too_large"
    assert oversized["error"]["details"]["max_bytes"] == 64

    invalid_course = items_by_filename["badcourse.pdf"]
    assert invalid_course["error"]["code"] == "source.invalid_course"
    assert invalid_course["error"]["details"]["field"] == "course"

    invalid_sensitivity = items_by_filename["badsensitivity.pdf"]
    assert invalid_sensitivity["error"]["code"] == "source.invalid_sensitivity"
    assert invalid_sensitivity["error"]["details"]["field"] == "sensitivity"

    invalid_kind = items_by_filename["badkind.pdf"]
    assert invalid_kind["error"]["code"] == "source.invalid_kind"
    assert invalid_kind["error"]["details"]["field"] == "kind"

    listed = (await client.get("/api/sources")).json()["items"]
    assert [item["filename"] for item in listed] == ["valid.pdf"]

    retry = await client.post(
        f"/api/sources/batches/{batch['id']}/items/{empty['id']}/retry",
        headers=headers,
    )
    assert retry.status_code == 409
    assert retry.json()["error"]["code"] == "source.batch_item_not_retryable"

    malformed = await client.post(
        "/api/sources/batches",
        data={
            "default_course": "ada",
            "default_sensitivity": "course",
            "items": "not json",
        },
        files=[("files", ("valid.pdf", b"%PDF-1.4 small", "application/pdf"))],
        headers=headers,
    )
    assert malformed.status_code == 400
    assert malformed.json()["error"]["code"] == "source.invalid_metadata"


async def test_batch_import_reimports_bytes_of_trashed_sources(
    client: httpx.AsyncClient, login
) -> None:
    headers = await authenticate(client, login)
    original = (await upload_source(client, headers, title="Trashed original")).json()
    trashed = await client.post(f"/api/sources/{original['id']}/trash", headers=headers)
    assert trashed.status_code == 200, trashed.text

    response = await upload_batch(
        client,
        headers,
        [("ada_sample.pdf", fixture_bytes("ada_sample.pdf"))],
    )
    assert response.status_code == 201, response.text
    item = response.json()["items"][0]
    assert item["state"] == "queued"
    assert item["duplicate"] is None
    assert item["source_id"] is not None
    assert item["source_id"] != original["id"]


async def test_batch_import_resolves_duplicate_hashes_per_file(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    existing = (await upload_source(client, headers)).json()

    response = await upload_batch(
        client,
        headers,
        [
            ("ada_sample.pdf", fixture_bytes("ada_sample.pdf")),
            ("ada_td.docx", fixture_bytes("ada_td.docx")),
            ("first.pptx", fixture_bytes("ada_slides.pptx")),
            ("second.pptx", fixture_bytes("ada_slides.pptx")),
        ],
        items=[
            {},
            {"title": "Nouveau TD"},
            {"title": "Premier jeu"},
            {
                "title": "Deuxième jeu",
                "course": "euler",
                "kind": "td",
                "sensitivity": "personal",
            },
        ],
    )
    assert response.status_code == 201, response.text
    batch = response.json()
    assert batch["total_count"] == 4
    assert batch["failed_count"] == 0
    assert batch["in_flight_count"] == 2
    assert batch["completed"] is False

    items_by_filename = {item["filename"]: item for item in batch["items"]}
    duplicate_existing = items_by_filename["ada_sample.pdf"]
    assert duplicate_existing["source_id"] is None
    assert duplicate_existing["state"] == "duplicate"
    assert duplicate_existing["status"] == "duplicate"
    assert duplicate_existing["error"] is None
    assert duplicate_existing["retryable"] is False
    assert duplicate_existing["duplicate"] == {
        "existing_source_id": existing["id"],
        "existing_source_title": existing["title"],
        "existing_source_course": existing["course"],
        "existing_source_version": 1,
        "decision": None,
        "pending": True,
    }

    new_source = items_by_filename["ada_td.docx"]
    assert new_source["source_id"] is not None
    assert new_source["error"] is None

    first_deck = items_by_filename["first.pptx"]
    assert first_deck["source_id"] is not None
    duplicate_in_batch = items_by_filename["second.pptx"]
    assert duplicate_in_batch["source_id"] is None
    assert duplicate_in_batch["state"] == "duplicate"
    assert duplicate_in_batch["duplicate"] == {
        "existing_source_id": first_deck["source_id"],
        "existing_source_title": "Premier jeu",
        "existing_source_course": "ada",
        "existing_source_version": 1,
        "decision": None,
        "pending": True,
    }

    # Pending duplicate choices persist across reload and stay per file.
    reloaded = (await client.get(f"/api/sources/batches/{batch['id']}")).json()
    assert {item["filename"]: item["state"] for item in reloaded["items"]} == {
        "ada_sample.pdf": "duplicate",
        "ada_td.docx": "queued",
        "first.pptx": "queued",
        "second.pptx": "duplicate",
    }
    assert (
        next(item for item in reloaded["items"] if item["filename"] == "ada_sample.pdf")[
            "duplicate"
        ]["pending"]
        is True
    )

    # Pending duplicate rows are not failed ingestion rows and cannot be retried.
    retry_duplicate = await client.post(
        f"/api/sources/batches/{batch['id']}/items/{duplicate_existing['id']}/retry",
        headers=headers,
    )
    assert retry_duplicate.status_code == 409
    assert retry_duplicate.json()["error"]["code"] == "source.batch_item_not_retryable"

    # Skip leaves the existing source untouched and does not block other rows.
    skipped = await client.post(
        f"/api/sources/batches/{batch['id']}/items/{duplicate_existing['id']}/duplicate",
        json={"decision": "skip"},
        headers=headers,
    )
    assert skipped.status_code == 202, skipped.text
    skipped_batch = skipped.json()
    skipped_item = next(
        item for item in skipped_batch["items"] if item["id"] == duplicate_existing["id"]
    )
    assert skipped_item["state"] == "skipped"
    assert skipped_item["status"] == "skipped"
    assert skipped_item["source_id"] is None
    assert skipped_item["error"] is None
    assert skipped_item["retryable"] is False
    assert skipped_item["duplicate"]["decision"] == "skip"
    assert skipped_item["duplicate"]["pending"] is False
    pending_after_skip = next(
        item for item in skipped_batch["items"] if item["filename"] == "second.pptx"
    )
    assert pending_after_skip["state"] == "duplicate"
    assert pending_after_skip["duplicate"]["pending"] is True
    assert pending_after_skip["source_id"] is None

    untouched = (await client.get(f"/api/sources/{existing['id']}")).json()
    assert untouched["status"] == "queued"
    assert untouched["version"] == 1

    # Add as new version links the existing document and uses the row's metadata.
    added = await client.post(
        f"/api/sources/batches/{batch['id']}/items/{duplicate_in_batch['id']}/duplicate",
        json={"decision": "add_version"},
        headers=headers,
    )
    assert added.status_code == 202, added.text
    added_batch = added.json()
    versioned_item = next(
        item for item in added_batch["items"] if item["id"] == duplicate_in_batch["id"]
    )
    assert versioned_item["state"] == "queued"
    assert versioned_item["source_id"] is not None
    assert versioned_item["error"] is None
    assert versioned_item["duplicate"]["decision"] == "add_version"
    assert versioned_item["duplicate"]["pending"] is False
    new_version = (await client.get(f"/api/sources/{versioned_item['source_id']}")).json()
    first_source = (await client.get(f"/api/sources/{first_deck['source_id']}")).json()
    assert new_version["id"] != first_source["id"]
    assert new_version["document_id"] == first_source["document_id"]
    assert new_version["version"] == 2
    assert new_version["title"] == "Deuxième jeu"
    assert new_version["course"] == "euler"
    assert new_version["kind"] == "td"
    assert new_version["sensitivity"] == "personal"
    # The prior version remains untouched until the new source is ready.
    assert first_source["status"] == "queued"

    # Same decision is idempotent; changing a persisted decision is rejected.
    idempotent = await client.post(
        f"/api/sources/batches/{batch['id']}/items/{duplicate_in_batch['id']}/duplicate",
        json={"decision": "add_version"},
        headers=headers,
    )
    assert idempotent.status_code == 202
    idempotent_item = next(
        item for item in idempotent.json()["items"] if item["id"] == duplicate_in_batch["id"]
    )
    assert idempotent_item["source_id"] == versioned_item["source_id"]
    changed = await client.post(
        f"/api/sources/batches/{batch['id']}/items/{duplicate_in_batch['id']}/duplicate",
        json={"decision": "skip"},
        headers=headers,
    )
    assert changed.status_code == 409
    assert changed.json()["error"]["code"] == "source.duplicate_already_decided"
    not_duplicate = await client.post(
        f"/api/sources/batches/{batch['id']}/items/{new_source['id']}/duplicate",
        json={"decision": "skip"},
        headers=headers,
    )
    assert not_duplicate.status_code == 409
    assert not_duplicate.json()["error"]["code"] == "source.batch_item_not_duplicate"

    # Both per-file choices survive another reload before the worker runs.
    reloaded_after = (await client.get(f"/api/sources/batches/{batch['id']}")).json()
    by_id = {item["id"]: item for item in reloaded_after["items"]}
    assert by_id[duplicate_existing["id"]]["state"] == "skipped"
    assert by_id[duplicate_existing["id"]]["duplicate"]["decision"] == "skip"
    assert by_id[duplicate_in_batch["id"]]["duplicate"]["decision"] == "add_version"
    assert by_id[duplicate_in_batch["id"]]["source_id"] == versioned_item["source_id"]

    worker = Worker(
        settings,
        database,
        worker_id="batch-duplicate-test",
        converter=FakeConverter(simple_document()),
    )
    assert await run_worker_jobs(worker) == 4

    completed = (await client.get(f"/api/sources/batches/{batch['id']}")).json()
    assert completed["completed"] is True
    assert completed["status"] == "completed"
    assert completed["failed_count"] == 0
    assert completed["ready_count"] == 2
    assert completed["draft_prompt"] is not None
    assert "Nouveau TD" in completed["draft_prompt"]
    # Personal new versions stay local-only and never enter chat prompts.
    assert "Deuxième jeu" not in completed["draft_prompt"]
    assert "Premier jeu" not in completed["draft_prompt"]
    completed_by_id = {item["id"]: item for item in completed["items"]}
    assert completed_by_id[duplicate_existing["id"]]["state"] == "skipped"
    assert completed_by_id[first_deck["id"]]["state"] == "superseded"
    assert completed_by_id[duplicate_in_batch["id"]]["state"] == "ready"

    existing_after = (await client.get(f"/api/sources/{existing['id']}")).json()
    assert existing_after["status"] == "ready"
    assert existing_after["version"] == 1
    first_after = (await client.get(f"/api/sources/{first_deck['source_id']}")).json()
    assert first_after["status"] == "superseded"
    new_after = (await client.get(f"/api/sources/{versioned_item['source_id']}")).json()
    assert new_after["status"] == "ready"
    assert new_after["version"] == 2
    assert (await client.get(f"/api/sources/{first_deck['source_id']}/pages/1")).status_code == 200


async def test_batch_duplicate_add_version_supersedes_only_after_ready_and_retry_keeps_decision(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    existing = (await upload_source(client, headers)).json()

    initial_worker = Worker(
        settings,
        database,
        worker_id="batch-duplicate-ready",
        converter=SelectiveConverter(),
    )
    assert await run_worker_jobs(initial_worker) == 1
    ready_existing = (await client.get(f"/api/sources/{existing['id']}")).json()
    assert ready_existing["status"] == "ready"

    response = await upload_batch(
        client,
        headers,
        [
            ("ada_sample.pdf", fixture_bytes("ada_sample.pdf")),
            ("ada_td.docx", fixture_bytes("ada_td.docx")),
        ],
        items=[
            {
                "title": "Copie examen",
                "course": "euler",
                "kind": "exam",
                "sensitivity": "course",
            },
            {"title": "TD Ada"},
        ],
    )
    assert response.status_code == 201, response.text
    batch = response.json()
    duplicate_item = next(item for item in batch["items"] if item["filename"] == "ada_sample.pdf")
    assert duplicate_item["duplicate"]["existing_source_version"] == 1

    decided = await client.post(
        f"/api/sources/batches/{batch['id']}/items/{duplicate_item['id']}/duplicate",
        json={"decision": "add_version"},
        headers=headers,
    )
    assert decided.status_code == 202, decided.text
    decided_item = next(
        item for item in decided.json()["items"] if item["id"] == duplicate_item["id"]
    )
    version_source_id = decided_item["source_id"]
    assert version_source_id is not None

    converter = SelectiveConverter(failing_suffix=".pdf")
    worker = Worker(
        settings,
        database,
        worker_id="batch-duplicate-retry",
        converter=converter,
    )
    assert await run_worker_jobs(worker) == 2

    failed = (await client.get(f"/api/sources/batches/{batch['id']}")).json()
    assert failed["completed"] is False
    assert failed["failed_count"] == 1
    failed_item = next(item for item in failed["items"] if item["id"] == duplicate_item["id"])
    assert failed_item["state"] == "failed"
    assert failed_item["retryable"] is True
    assert failed_item["source_id"] == version_source_id
    assert failed_item["error"]["code"] == "source.ingestion_failed"
    assert failed_item["duplicate"]["decision"] == "add_version"
    assert failed_item["duplicate"]["pending"] is False

    # A failed new version leaves the prior version ready.
    prior_after_failure = (await client.get(f"/api/sources/{existing['id']}")).json()
    assert prior_after_failure["status"] == "ready"
    failed_version = (await client.get(f"/api/sources/{version_source_id}")).json()
    assert failed_version["status"] == "failed"
    assert failed_version["version"] == 2

    # The per-file decision survives a reload and is kept when the failed file retries.
    reloaded = (await client.get(f"/api/sources/batches/{batch['id']}")).json()
    reloaded_item = next(item for item in reloaded["items"] if item["id"] == duplicate_item["id"])
    assert reloaded_item["duplicate"]["decision"] == "add_version"
    assert reloaded_item["duplicate"]["pending"] is False

    retry = await client.post(
        f"/api/sources/batches/{batch['id']}/items/{duplicate_item['id']}/retry",
        headers=headers,
    )
    assert retry.status_code == 202, retry.text
    retried_item = next(
        item for item in retry.json()["items"] if item["id"] == duplicate_item["id"]
    )
    assert retried_item["state"] == "queued"
    assert retried_item["source_id"] == version_source_id
    assert retried_item["duplicate"]["decision"] == "add_version"
    assert retried_item["duplicate"]["pending"] is False

    converter.failing_suffix = None
    assert await worker.run_once() is True

    completed = (await client.get(f"/api/sources/batches/{batch['id']}")).json()
    assert completed["completed"] is True
    assert completed["ready_count"] == 2
    assert completed["failed_count"] == 0
    assert completed["draft_prompt"] is not None
    assert "Copie examen" in completed["draft_prompt"]
    assert "TD Ada" in completed["draft_prompt"]

    prior_after_ready = (await client.get(f"/api/sources/{existing['id']}")).json()
    assert prior_after_ready["status"] == "superseded"
    assert prior_after_ready["version"] == 1
    assert (await client.get(f"/api/sources/{existing['id']}/pages/1")).status_code == 200
    new_after_ready = (await client.get(f"/api/sources/{version_source_id}")).json()
    assert new_after_ready["status"] == "ready"
    assert new_after_ready["version"] == 2
    assert new_after_ready["document_id"] == existing["document_id"]
    assert new_after_ready["title"] == "Copie examen"
    assert new_after_ready["course"] == "euler"
    assert new_after_ready["kind"] == "exam"
    assert new_after_ready["sensitivity"] == "course"


async def test_batch_duplicate_requires_valid_metadata_before_resolution(
    client: httpx.AsyncClient, login
) -> None:
    headers = await authenticate(client, login)
    existing = (await upload_source(client, headers)).json()

    response = await upload_batch(
        client,
        headers,
        [
            ("bad_course.pdf", fixture_bytes("ada_sample.pdf")),
            ("bad_sensitivity.pdf", fixture_bytes("ada_sample.pdf")),
            ("bad_kind.pdf", fixture_bytes("ada_sample.pdf")),
            ("dup_valid.pdf", fixture_bytes("ada_sample.pdf")),
        ],
        items=[
            {"course": "biology"},
            {"sensitivity": "secret"},
            {"kind": "flashcards"},
            {
                "title": "  ",
                "course": "euler",
                "kind": "td",
                "sensitivity": "personal",
            },
        ],
    )
    assert response.status_code == 201, response.text
    batch = response.json()
    items_by_filename = {item["filename"]: item for item in batch["items"]}

    expected_errors = {
        "bad_course.pdf": ("source.invalid_course", "course"),
        "bad_sensitivity.pdf": ("source.invalid_sensitivity", "sensitivity"),
        "bad_kind.pdf": ("source.invalid_kind", "kind"),
    }
    for filename, (code, field) in expected_errors.items():
        item = items_by_filename[filename]
        assert item["state"] == "failed"
        assert item["source_id"] is None
        assert item["duplicate"] is None
        assert item["error"]["code"] == code
        assert item["error"]["details"]["field"] == field

        decision = await client.post(
            f"/api/sources/batches/{batch['id']}/items/{item['id']}/duplicate",
            json={"decision": "add_version"},
            headers=headers,
        )
        assert decision.status_code == 409
        assert decision.json()["error"]["code"] == "source.batch_item_not_duplicate"

    valid_duplicate = items_by_filename["dup_valid.pdf"]
    assert valid_duplicate["state"] == "duplicate"
    assert valid_duplicate["title"] == "Dup valid"
    assert valid_duplicate["course"] == "euler"
    assert valid_duplicate["kind"] == "td"
    assert valid_duplicate["sensitivity"] == "personal"
    assert valid_duplicate["duplicate"]["existing_source_id"] == existing["id"]

    decided = await client.post(
        f"/api/sources/batches/{batch['id']}/items/{valid_duplicate['id']}/duplicate",
        json={"decision": "add_version"},
        headers=headers,
    )
    assert decided.status_code == 202, decided.text
    decided_item = next(
        item for item in decided.json()["items"] if item["id"] == valid_duplicate["id"]
    )
    new_version = (await client.get(f"/api/sources/{decided_item['source_id']}")).json()
    assert new_version["document_id"] == existing["document_id"]
    assert new_version["version"] == 2
    assert new_version["title"] == "Dup valid"
    assert new_version["course"] == "euler"
    assert new_version["kind"] == "td"
    assert new_version["sensitivity"] == "personal"


async def test_batch_duplicate_decision_revalidates_stored_metadata(
    client: httpx.AsyncClient, login, database: Database
) -> None:
    headers = await authenticate(client, login)
    existing = (await upload_source(client, headers)).json()
    response = await upload_batch(
        client,
        headers,
        [("dup_valid.pdf", fixture_bytes("ada_sample.pdf"))],
        items=[
            {
                "title": "Doublon valide",
                "course": "euler",
                "kind": "td",
                "sensitivity": "course",
            }
        ],
    )
    assert response.status_code == 201, response.text
    batch = response.json()
    item_id = batch["items"][0]["id"]

    for field, value, code in [
        ("course", "biology", "source.invalid_course"),
        ("sensitivity", "secret", "source.invalid_sensitivity"),
        ("kind", "flashcards", "source.invalid_kind"),
    ]:
        async with database.session() as session:
            item = await session.get(SourceBatchItem, uuid.UUID(item_id))
            assert item is not None
            item.title = "Doublon valide"
            item.course = "euler"
            item.kind = "td"
            item.sensitivity = "course"
            setattr(item, field, value)
            await session.commit()

        rejected = await client.post(
            f"/api/sources/batches/{batch['id']}/items/{item_id}/duplicate",
            json={"decision": "add_version"},
            headers=headers,
        )
        assert rejected.status_code == 409, rejected.text
        assert rejected.json()["error"]["code"] == code

        async with database.session() as session:
            item = await session.get(SourceBatchItem, uuid.UUID(item_id))
            assert item is not None
            assert item.duplicate_decision is None
            assert item.source_id is None

    # A blank stored title is re-detected from the filename at decision time.
    async with database.session() as session:
        item = await session.get(SourceBatchItem, uuid.UUID(item_id))
        assert item is not None
        item.title = "  "
        item.course = "euler"
        item.kind = "td"
        item.sensitivity = "personal"
        await session.commit()

    decided = await client.post(
        f"/api/sources/batches/{batch['id']}/items/{item_id}/duplicate",
        json={"decision": "add_version"},
        headers=headers,
    )
    assert decided.status_code == 202, decided.text
    decided_item = next(item for item in decided.json()["items"] if item["id"] == item_id)
    new_version = (await client.get(f"/api/sources/{decided_item['source_id']}")).json()
    assert new_version["document_id"] == existing["document_id"]
    assert new_version["version"] == 2
    assert new_version["title"] == "Dup valid"
    assert new_version["course"] == "euler"
    assert new_version["kind"] == "td"
    assert new_version["sensitivity"] == "personal"


async def test_batch_duplicate_pending_is_isolated_from_sibling_ingestion_and_retry(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
) -> None:
    headers = await authenticate(client, login)
    existing = (await upload_source(client, headers)).json()
    initial_worker = Worker(
        settings,
        database,
        worker_id="batch-isolation-existing",
        converter=SelectiveConverter(),
    )
    assert await run_worker_jobs(initial_worker) == 1
    assert (await client.get(f"/api/sources/{existing['id']}")).json()["status"] == "ready"

    response = await upload_batch(
        client,
        headers,
        [
            ("ada_sample.pdf", fixture_bytes("ada_sample.pdf")),
            ("ada_td.docx", fixture_bytes("ada_td.docx")),
            ("broken.pptx", fixture_bytes("ada_slides.pptx")),
        ],
        items=[
            {"title": "Doublon"},
            {"title": "TD OK"},
            {"title": "Diapo cassée"},
        ],
    )
    assert response.status_code == 201, response.text
    batch = response.json()
    by_filename = {item["filename"]: item for item in batch["items"]}
    duplicate_item = by_filename["ada_sample.pdf"]
    assert duplicate_item["state"] == "duplicate"
    assert duplicate_item["duplicate"]["pending"] is True

    converter = SelectiveConverter(failing_suffix=".pptx")
    worker = Worker(
        settings,
        database,
        worker_id="batch-isolation-worker",
        converter=converter,
    )
    assert await run_worker_jobs(worker) == 2

    after_failure = (await client.get(f"/api/sources/batches/{batch['id']}")).json()
    after_failure_items = {item["filename"]: item for item in after_failure["items"]}
    assert after_failure_items["ada_td.docx"]["state"] == "ready"
    assert after_failure_items["broken.pptx"]["state"] == "failed"
    assert after_failure_items["broken.pptx"]["retryable"] is True
    pending = after_failure_items["ada_sample.pdf"]
    assert pending["state"] == "duplicate"
    assert pending["duplicate"]["decision"] is None
    assert pending["duplicate"]["pending"] is True
    assert pending["duplicate"]["existing_source_id"] == existing["id"]
    assert after_failure["completed"] is False
    assert after_failure["ready_count"] == 1
    assert after_failure["failed_count"] == 1

    retry = await client.post(
        f"/api/sources/batches/{batch['id']}/items/{after_failure_items['broken.pptx']['id']}/retry",
        headers=headers,
    )
    assert retry.status_code == 202, retry.text
    retried_items = {item["filename"]: item for item in retry.json()["items"]}
    assert retried_items["broken.pptx"]["state"] == "queued"
    assert retried_items["ada_td.docx"]["state"] == "ready"
    pending_after_retry = retried_items["ada_sample.pdf"]
    assert pending_after_retry["state"] == "duplicate"
    assert pending_after_retry["duplicate"]["decision"] is None
    assert pending_after_retry["duplicate"]["pending"] is True

    converter.failing_suffix = None
    assert await run_worker_jobs(worker) == 1
    after_retry = (await client.get(f"/api/sources/batches/{batch['id']}")).json()
    after_retry_items = {item["filename"]: item for item in after_retry["items"]}
    assert after_retry_items["broken.pptx"]["state"] == "ready"
    assert after_retry["ready_count"] == 2
    assert after_retry["failed_count"] == 0
    # Unresolved duplicate choices keep the batch open so the completion draft
    # waits for every file, while sibling ingestion and retries run normally.
    assert after_retry["completed"] is False
    assert after_retry_items["ada_sample.pdf"]["state"] == "duplicate"
    assert after_retry_items["ada_sample.pdf"]["duplicate"]["pending"] is True

    skipped = await client.post(
        f"/api/sources/batches/{batch['id']}/items/{duplicate_item['id']}/duplicate",
        json={"decision": "skip"},
        headers=headers,
    )
    assert skipped.status_code == 202, skipped.text
    completed = skipped.json()
    assert completed["completed"] is True
    assert completed["status"] == "completed"
    assert completed["ready_count"] == 2
    assert completed["failed_count"] == 0
    assert completed["draft_prompt"] is not None
    assert "TD OK" in completed["draft_prompt"]
    assert "Diapo cassée" in completed["draft_prompt"]
    assert "Doublon" not in completed["draft_prompt"]


async def test_batch_worker_isolates_failure_and_retries_without_restarting_others(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
    fake_upstream: FakeUpstream,
) -> None:
    headers = await authenticate(client, login)
    response = await upload_batch(
        client,
        headers,
        [
            ("ada_sample.pdf", fixture_bytes("ada_sample.pdf")),
            ("fail_td.docx", fixture_bytes("ada_td.docx")),
            ("ada_slides.pptx", fixture_bytes("ada_slides.pptx")),
        ],
        items=[
            {"title": "Cours PDF"},
            {"title": "TD cassé"},
            {"title": "Diapositives"},
        ],
    )
    assert response.status_code == 201, response.text
    batch = response.json()
    batch_id = batch["id"]

    # Reload recovery: the batch and all file rows exist before any worker runs.
    reloaded = (await client.get(f"/api/sources/batches/{batch_id}")).json()
    assert reloaded["id"] == batch_id
    assert [item["state"] for item in reloaded["items"]] == [
        "queued",
        "queued",
        "queued",
    ]
    listed_batches = (await client.get("/api/sources/batches")).json()["items"]
    assert batch_id in [item["id"] for item in listed_batches]

    converter = SelectiveConverter(failing_suffix=".docx")
    worker = Worker(settings, database, worker_id="batch-test", converter=converter)
    processed = await run_worker_jobs(worker)
    assert processed == 3

    after_failure = (await client.get(f"/api/sources/batches/{batch_id}")).json()
    items_by_title = {item["title"]: item for item in after_failure["items"]}
    assert items_by_title["Cours PDF"]["state"] == "ready"
    assert items_by_title["Cours PDF"]["progress"] == 100
    assert items_by_title["Diapositives"]["state"] == "ready"
    failed_item = items_by_title["TD cassé"]
    assert failed_item["state"] == "failed"
    assert failed_item["retryable"] is True
    assert failed_item["error"]["code"] == "source.ingestion_failed"
    assert "Docling a échoué" in failed_item["error"]["message"]
    assert failed_item["job"]["status"] == "queued"
    assert failed_item["job"]["stage"] == "retry_scheduled"
    # The worker scheduled another attempt, so the batch is not complete yet and
    # the browser keeps polling while the failed row remains retryable.
    assert after_failure["completed"] is False
    assert after_failure["status"] == "processing"
    assert after_failure["in_flight_count"] == 1
    assert after_failure["ready_count"] == 2
    assert after_failure["failed_count"] == 1
    assert after_failure["draft_prompt"] is None

    successful_ids = {
        items_by_title["Cours PDF"]["source_id"]: items_by_title["Cours PDF"]["job"]["id"],
        items_by_title["Diapositives"]["source_id"]: items_by_title["Diapositives"]["job"]["id"],
    }
    calls_before_retry = list(converter.calls)

    retry = await client.post(
        f"/api/sources/batches/{batch_id}/items/{failed_item['id']}/retry",
        headers=headers,
    )
    assert retry.status_code == 202, retry.text
    retried = retry.json()
    retried_item = next(item for item in retried["items"] if item["id"] == failed_item["id"])
    assert retried_item["state"] == "queued"
    assert retried_item["retryable"] is False
    assert retried_item["job"]["status"] == "queued"
    assert retried_item["job"]["id"] != failed_item["job"]["id"]
    assert retried["completed"] is False
    assert retried["status"] == "processing"

    for item in retried["items"]:
        if item["source_id"] in successful_ids:
            assert item["state"] == "ready"
            assert item["job"]["id"] == successful_ids[item["source_id"]]

    # No wiki concept drafting and no automatic chat message after import.
    assert fake_upstream.drafting_requests == []
    assert fake_upstream.chat_requests == []
    async with database.session() as session:
        concept_pages = list(
            await session.scalars(select(WikiPage).where(WikiPage.type == "concept"))
        )
    assert concept_pages == []

    converter.failing_suffix = None
    assert await worker.run_once() is True
    completed = (await client.get(f"/api/sources/batches/{batch_id}")).json()
    assert completed["completed"] is True
    assert completed["status"] == "completed"
    assert completed["ready_count"] == 3
    assert completed["failed_count"] == 0
    assert "TD cassé" in completed["draft_prompt"]
    assert all(item["state"] == "ready" for item in completed["items"])
    assert len(converter.calls) == len(calls_before_retry) + 1
    assert sorted(Path(call).suffix for call in converter.calls).count(".docx") == 2
    assert sorted(Path(call).suffix for call in converter.calls).count(".pdf") == 1
    assert sorted(Path(call).suffix for call in converter.calls).count(".pptx") == 1

    async with database.session() as session:
        old_job = await session.get(Job, failed_item["job"]["id"])
        assert old_job is not None
        assert old_job.status == "cancelled"
        source = await session.get(Source, items_by_title["Cours PDF"]["source_id"])
        assert source is not None
        assert source.status == "ready"

    ready_retry = await client.post(
        f"/api/sources/batches/{batch_id}/items/{items_by_title['Cours PDF']['id']}/retry",
        headers=headers,
    )
    assert ready_retry.status_code == 409
    assert ready_retry.json()["error"]["code"] == "source.batch_item_not_retryable"


async def test_batch_completes_after_terminal_worker_failure(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ingestion_max_attempts", 1)
    headers = await authenticate(client, login)
    response = await upload_batch(
        client,
        headers,
        [("fail_td.docx", fixture_bytes("ada_td.docx"))],
    )
    assert response.status_code == 201, response.text
    batch_id = response.json()["id"]

    worker = Worker(
        settings,
        database,
        worker_id="batch-terminal-failure",
        converter=SelectiveConverter(failing_suffix=".docx"),
    )
    assert await worker.run_once() is True

    failed = (await client.get(f"/api/sources/batches/{batch_id}")).json()
    assert failed["completed"] is True
    assert failed["status"] == "completed"
    assert failed["failed_count"] == 1
    assert failed["in_flight_count"] == 0
    assert failed["draft_prompt"] is None
    item = failed["items"][0]
    assert item["state"] == "failed"
    assert item["retryable"] is True
    assert item["job"]["status"] == "dead"


async def test_batch_sensitivity_keeps_personal_and_restricted_local(
    client: httpx.AsyncClient,
    login,
    settings,
    database: Database,
    fake_upstream: FakeUpstream,
) -> None:
    headers = await authenticate(client, login)
    response = await upload_batch(
        client,
        headers,
        [
            ("private_notes.pdf", fixture_bytes("ada_sample.pdf") + b"\n% private marker\n"),
            ("restricted_scan.png", fixture_bytes("ada_scan.png") + b"\n% restricted\n"),
            ("course_slides.pptx", fixture_bytes("ada_slides.pptx")),
        ],
        default_sensitivity="personal",
        items=[
            {},
            {"sensitivity": "restricted"},
            {"title": "Cours public", "sensitivity": "course"},
        ],
    )
    assert response.status_code == 201, response.text
    batch = response.json()
    assert batch["default_sensitivity"] == "personal"
    items_by_filename = {item["filename"]: item for item in batch["items"]}
    assert items_by_filename["private_notes.pdf"]["sensitivity"] == "personal"
    assert items_by_filename["restricted_scan.png"]["sensitivity"] == "restricted"
    assert items_by_filename["course_slides.pptx"]["sensitivity"] == "course"

    llama = FakeLlamaParse()
    worker = Worker(
        settings,
        database,
        worker_id="batch-sensitivity-test",
        converter=FakeConverter(low_quality_document()),
        llamaparse=LlamaParseClient(
            with_llamaparse_key(settings),
            transport=llama.transport,
        ),
        embedding=EmbeddingService(settings, http_transport=fake_upstream.transport),
    )
    processed = await run_worker_jobs(worker)
    assert processed == 3

    completed = (await client.get(f"/api/sources/batches/{batch['id']}")).json()
    assert completed["completed"] is True
    assert completed["ready_count"] == 3
    assert completed["draft_prompt"] is not None
    assert "Cours public" in completed["draft_prompt"]
    assert "Private notes" not in completed["draft_prompt"]
    assert "Restricted scan" not in completed["draft_prompt"]

    course_source_id = items_by_filename["course_slides.pptx"]["source_id"]
    sensitive_source_ids = {
        items_by_filename["private_notes.pdf"]["source_id"],
        items_by_filename["restricted_scan.png"]["source_id"],
    }

    # Only the course file crossed cloud boundaries: LlamaParse and embeddings.
    assert len(llama.requests) == 2
    for request in llama.requests:
        assert b"private marker" not in request.content
        assert b"% restricted" not in request.content
    assert fake_upstream.embedding_inputs != []

    async with database.session() as session:
        embedded_source_ids = {
            str(source_id)
            for source_id in await session.scalars(
                select(Chunk.source_id)
                .join(ChunkEmbedding, ChunkEmbedding.chunk_id == Chunk.id)
                .distinct()
            )
        }
        wiki_pages = list(await session.scalars(select(WikiPage)))
    assert embedded_source_ids == {course_source_id}
    assert all(source_id not in embedded_source_ids for source_id in sensitive_source_ids)
    assert all(page.course == "ada" and page.type == "source" for page in wiki_pages)
    assert all(not page.ai_generated for page in wiki_pages)
    assert fake_upstream.drafting_requests == []
    assert fake_upstream.chat_requests == []
