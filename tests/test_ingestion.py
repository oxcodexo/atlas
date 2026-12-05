from __future__ import annotations

import json

import httpx
from pydantic import SecretStr

from atlas.conversion import ConvertedBlock, ConvertedDocument, ConvertedPage
from atlas.db import Database
from atlas.llamaparse import LlamaParseClient
from atlas.worker import Worker
from tests.fakes import FakeConverter
from tests.test_sources import authenticate, fixture_bytes, upload_source


def low_quality_document() -> ConvertedDocument:
    return ConvertedDocument(
        pages=[
            ConvertedPage(
                page_number=1,
                markdown="# Structures\n\nUne liste chainee stocke des noeuds.",
                text="Une liste chainee stocke des noeuds.",
                width=595.0,
                height=842.0,
                blocks=[
                    ConvertedBlock(
                        kind="text",
                        text="Une liste chainee stocke des noeuds.",
                        markdown="Une liste chainee stocke des noeuds.",
                        bbox=[0.1, 0.2, 0.7, 0.3],
                    )
                ],
            ),
            ConvertedPage(
                page_number=2,
                markdown="",
                text="",
                width=595.0,
                height=842.0,
                blocks=[],
            ),
        ]
    )


class FakeLlamaParse:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.upload_status = 200
        self.pages = {
            2: {
                "page_number": 2,
                "success": True,
                "markdown": "# Page deux\n\nContenu lu par LlamaParse.",
                "text": "Page deux\nContenu lu par LlamaParse.",
                "confidence": 0.93,
            }
        }

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.method == "POST" and request.url.path.endswith("/parse/upload"):
            if self.upload_status >= 400:
                return httpx.Response(self.upload_status, json={"detail": "quota dépassé"})
            return httpx.Response(200, json={"id": "parse-job-1", "status": "PENDING"})
        if request.method == "GET" and "/parse/parse-job-1" in request.url.path:
            return httpx.Response(
                200,
                json={
                    "job": {"id": "parse-job-1", "status": "COMPLETED"},
                    "markdown": {"pages": list(self.pages.values())},
                    "text": {
                        "pages": [
                            {"page_number": page["page_number"], "text": page["text"]}
                            for page in self.pages.values()
                        ]
                    },
                    "metadata": {
                        "pages": [
                            {
                                "page_number": page["page_number"],
                                "confidence": page["confidence"],
                            }
                            for page in self.pages.values()
                        ]
                    },
                },
            )
        return httpx.Response(404, json={"error": "unknown fake path"})


def with_llamaparse_key(settings, key: str = "test-llama-key"):
    return settings.model_copy(update={"llama_cloud_api_key": SecretStr(key)})


async def test_quality_gate_falls_back_for_course_when_key_is_configured(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    created = (await upload_source(client, headers, sensitivity="course")).json()

    fake = FakeLlamaParse()
    converter = FakeConverter(low_quality_document())
    worker = Worker(
        settings,
        database,
        worker_id="ingestion-test",
        converter=converter,
        llamaparse=LlamaParseClient(with_llamaparse_key(settings), transport=fake.transport),
    )
    assert await worker.run_once() is True

    detail = (await client.get(f"/api/sources/{created['id']}")).json()
    assert detail["status"] == "ready"
    pages = (await client.get(f"/api/sources/{created['id']}/pages")).json()["items"]
    assert pages[0]["engine"] == "docling"
    assert pages[0]["quality_status"] == "pass"
    assert pages[1]["engine"] == "llamaparse"
    assert pages[1]["quality_status"] == "pass"
    assert pages[1]["quality_score"] >= 0.5
    assert "LlamaParse" in pages[1]["markdown"]

    assert len(fake.requests) == 2
    upload = fake.requests[0]
    assert upload.headers["authorization"] == "Bearer test-llama-key"
    assert b"target_pages" in upload.content
    assert b"2" in upload.content
    configuration = json.loads(_multipart_value(upload.content, "configuration"))
    assert configuration["page_ranges"]["target_pages"] == "2"

    assert (await client.get(f"/api/sources/{created['id']}/pages/2")).json()["text"] == (
        "Page deux\nContenu lu par LlamaParse."
    )


async def test_fallback_text_is_reassessed_by_the_local_quality_gate(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    created = (await upload_source(client, headers, sensitivity="course")).json()

    fake = FakeLlamaParse()
    fake.pages[2]["markdown"] = ""
    fake.pages[2]["text"] = ""
    fake.pages[2]["confidence"] = 0.99
    worker = Worker(
        settings,
        database,
        worker_id="ingestion-test",
        converter=FakeConverter(low_quality_document()),
        llamaparse=LlamaParseClient(with_llamaparse_key(settings), transport=fake.transport),
    )
    assert await worker.run_once() is True

    pages = (await client.get(f"/api/sources/{created['id']}/pages")).json()["items"]
    assert pages[1]["engine"] == "llamaparse"
    assert pages[1]["quality_status"] == "failed"
    assert pages[1]["quality_score"] < settings.ingestion_quality_threshold


async def test_quality_gate_never_sends_personal_content_to_llamaparse(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    created = (
        await upload_source(
            client,
            headers,
            filename="ada_sample.pdf",
            data=fixture_bytes("ada_sample.pdf") + b"\n% personal copy\n",
            sensitivity="personal",
        )
    ).json()

    fake = FakeLlamaParse()
    worker = Worker(
        settings,
        database,
        worker_id="ingestion-test",
        converter=FakeConverter(low_quality_document()),
        llamaparse=LlamaParseClient(with_llamaparse_key(settings), transport=fake.transport),
    )
    assert await worker.run_once() is True

    assert fake.requests == []
    pages = (await client.get(f"/api/sources/{created['id']}/pages")).json()["items"]
    assert pages[1]["engine"] == "docling"
    assert pages[1]["quality_status"] == "failed"


async def test_no_fallback_call_when_the_key_is_not_configured(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    created = (await upload_source(client, headers)).json()

    fake = FakeLlamaParse()
    worker = Worker(
        settings,
        database,
        worker_id="ingestion-test",
        converter=FakeConverter(low_quality_document()),
        llamaparse=LlamaParseClient(settings, transport=fake.transport),
    )
    assert await worker.run_once() is True

    assert fake.requests == []
    pages = (await client.get(f"/api/sources/{created['id']}/pages")).json()["items"]
    assert pages[1]["engine"] == "docling"
    assert pages[1]["quality_status"] == "failed"


def _multipart_value(body: bytes, name: str) -> str:
    marker = f'name="{name}"'.encode()
    start = body.index(marker)
    value_start = body.index(b"\r\n\r\n", start) + 4
    value_end = body.index(b"\r\n--", value_start)
    return body[value_start:value_end].decode()
