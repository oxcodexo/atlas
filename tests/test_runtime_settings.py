from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest
from asgi_lifespan import LifespanManager
from sqlalchemy import select

from atlas.config import Settings
from atlas.db import Database
from atlas.main import create_app
from atlas.models import SystemConfig
from tests.conftest import FakeUpstream
from tests.test_sources import authenticate, upload_source

INGESTION_KEYS = {
    "settings.ingestion.formula_enrichment",
    "settings.ingestion.llamaparse_fallback_enabled",
    "settings.ingestion.quality_threshold",
}

VALID_UPDATE = {
    "formula_enrichment": False,
    "llamaparse_fallback_enabled": False,
    "quality_threshold": 0.8,
}


@asynccontextmanager
async def settings_client(
    settings: Settings,
    fake_upstream: FakeUpstream,
    **updates: Any,
) -> AsyncIterator[httpx.AsyncClient]:
    application = create_app(
        settings.model_copy(update=updates),
        http_transport=fake_upstream.transport,
    )
    async with LifespanManager(application):
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client


def ingestion(body: dict[str, Any]) -> dict[str, Any]:
    return body["ingestion"]


async def test_settings_require_an_authenticated_session(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/settings")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "auth.unauthenticated"


async def test_get_settings_reports_only_the_allowlisted_ingestion_section(
    client: httpx.AsyncClient, login
) -> None:
    assert (await login(client)).status_code == 200

    response = await client.get("/api/settings")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"ingestion"}
    assert set(body["ingestion"]) == {
        "formula_enrichment",
        "llamaparse_fallback_enabled",
        "quality_threshold",
    }

    settings = body["ingestion"]
    assert settings["formula_enrichment"] == {
        "effective": True,
        "default": True,
        "reset_value": True,
        "source": "default",
        "constraints": {"type": "boolean"},
    }
    assert settings["llamaparse_fallback_enabled"] == {
        "effective": True,
        "default": True,
        "reset_value": True,
        "source": "default",
        "constraints": {"type": "boolean"},
    }
    assert settings["quality_threshold"] == {
        "effective": 0.5,
        "default": 0.5,
        "reset_value": 0.5,
        "source": "default",
        "constraints": {"type": "number", "minimum": 0.0, "maximum": 1.0},
    }


async def test_get_settings_never_exposes_secrets_or_model_assignments(
    client: httpx.AsyncClient, login
) -> None:
    assert (await login(client)).status_code == 200
    text = (await client.get("/api/settings")).text.lower()

    forbidden = (
        "secret_key",
        "db_password",
        "router_api_key",
        "llama_cloud_api_key",
        "http://",
        "https://",
        "chat_model",
        "embedding_model",
        "image",
    )
    for value in forbidden:
        assert value not in text


async def test_environment_values_set_the_reset_and_environment_source(
    settings: Settings, fake_upstream: FakeUpstream, login
) -> None:
    async with settings_client(
        settings,
        fake_upstream,
        docling_formula_enrichment=False,
        llamaparse_fallback_enabled=False,
        ingestion_quality_threshold=0.75,
    ) as client:
        assert (await login(client)).status_code == 200
        body = ingestion((await client.get("/api/settings")).json())

        assert body["formula_enrichment"]["effective"] is False
        assert body["formula_enrichment"]["default"] is True
        assert body["formula_enrichment"]["reset_value"] is False
        assert body["formula_enrichment"]["source"] == "environment"

        assert body["llamaparse_fallback_enabled"]["effective"] is False
        assert body["llamaparse_fallback_enabled"]["reset_value"] is False
        assert body["llamaparse_fallback_enabled"]["source"] == "environment"

        assert body["quality_threshold"]["effective"] == 0.75
        assert body["quality_threshold"]["default"] == 0.5
        assert body["quality_threshold"]["reset_value"] == 0.75
        assert body["quality_threshold"]["source"] == "environment"


async def test_put_saves_the_whole_section_and_reports_database_source(
    client: httpx.AsyncClient, login, database: Database
) -> None:
    headers = await authenticate(client, login)

    response = await client.put("/api/settings/ingestion", json=VALID_UPDATE, headers=headers)
    assert response.status_code == 200
    body = ingestion(response.json())
    assert body["formula_enrichment"]["effective"] is False
    assert body["formula_enrichment"]["source"] == "database"
    assert body["llamaparse_fallback_enabled"]["effective"] is False
    assert body["llamaparse_fallback_enabled"]["source"] == "database"
    assert body["quality_threshold"]["effective"] == 0.8
    assert body["quality_threshold"]["source"] == "database"
    assert body["formula_enrichment"]["default"] is True
    assert body["formula_enrichment"]["reset_value"] is True

    assert ingestion((await client.get("/api/settings")).json()) == body

    async with database.session() as session:
        stored = {row.key: row.value for row in (await session.scalars(select(SystemConfig))).all()}
    assert stored == {
        "settings.ingestion.formula_enrichment": False,
        "settings.ingestion.llamaparse_fallback_enabled": False,
        "settings.ingestion.quality_threshold": 0.8,
    }


async def test_put_respects_environment_values_as_the_reset_value(
    settings: Settings, fake_upstream: FakeUpstream, login
) -> None:
    async with settings_client(
        settings,
        fake_upstream,
        ingestion_quality_threshold=0.7,
    ) as client:
        headers = await authenticate(client, login)
        response = await client.put(
            "/api/settings/ingestion",
            json={**VALID_UPDATE, "quality_threshold": 0.9},
            headers=headers,
        )
        assert response.status_code == 200
        quality = ingestion(response.json())["quality_threshold"]
        assert quality["effective"] == 0.9
        assert quality["default"] == 0.5
        assert quality["reset_value"] == 0.7
        assert quality["source"] == "database"


async def test_delete_removes_the_overrides_and_restores_the_reset_value(
    client: httpx.AsyncClient, login, database: Database
) -> None:
    headers = await authenticate(client, login)
    assert (
        await client.put("/api/settings/ingestion", json=VALID_UPDATE, headers=headers)
    ).status_code == 200

    response = await client.delete("/api/settings/ingestion", headers=headers)
    assert response.status_code == 200
    body = ingestion(response.json())
    assert body["formula_enrichment"]["effective"] is True
    assert body["formula_enrichment"]["source"] == "default"
    assert body["llamaparse_fallback_enabled"]["effective"] is True
    assert body["quality_threshold"]["effective"] == 0.5
    assert body["quality_threshold"]["source"] == "default"

    async with database.session() as session:
        assert (await session.scalars(select(SystemConfig))).all() == []


async def test_invalid_section_is_rejected_atomically_with_field_errors(
    client: httpx.AsyncClient, login, database: Database
) -> None:
    headers = await authenticate(client, login)
    valid = {
        "formula_enrichment": True,
        "llamaparse_fallback_enabled": True,
        "quality_threshold": 0.6,
    }
    assert (
        await client.put("/api/settings/ingestion", json=valid, headers=headers)
    ).status_code == 200

    response = await client.put(
        "/api/settings/ingestion",
        json={
            "formula_enrichment": "sometimes",
            "llamaparse_fallback_enabled": True,
            "quality_threshold": 1.5,
        },
        headers=headers,
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "settings.invalid"
    fields = error["details"]["fields"]
    assert set(fields) == {"formula_enrichment", "quality_threshold"}
    assert fields["formula_enrichment"]["code"] == "settings.field.boolean"
    assert fields["quality_threshold"]["code"] == "settings.field.range"
    assert fields["quality_threshold"]["params"] == {"minimum": 0.0, "maximum": 1.0}

    unchanged = ingestion((await client.get("/api/settings")).json())
    assert unchanged["formula_enrichment"]["effective"] is True
    assert unchanged["llamaparse_fallback_enabled"]["effective"] is True
    assert unchanged["quality_threshold"]["effective"] == 0.6

    async with database.session() as session:
        stored = {row.key: row.value for row in (await session.scalars(select(SystemConfig))).all()}
    assert stored == {
        "settings.ingestion.formula_enrichment": True,
        "settings.ingestion.llamaparse_fallback_enabled": True,
        "settings.ingestion.quality_threshold": 0.6,
    }


@pytest.mark.parametrize(
    ("payload", "field", "code"),
    [
        (
            {"llamaparse_fallback_enabled": True, "quality_threshold": 0.5},
            "formula_enrichment",
            "settings.field.required",
        ),
        (
            {
                "formula_enrichment": True,
                "llamaparse_fallback_enabled": True,
                "quality_threshold": None,
            },
            "quality_threshold",
            "settings.field.number",
        ),
        (
            {
                "formula_enrichment": True,
                "llamaparse_fallback_enabled": True,
                "quality_threshold": 0.5,
                "chat_model": "evil/model",
            },
            "chat_model",
            "settings.field.unknown",
        ),
    ],
)
async def test_invalid_fields_are_rejected_without_writing(
    client: httpx.AsyncClient,
    login,
    payload: dict[str, Any],
    field: str,
    code: str,
) -> None:
    headers = await authenticate(client, login)
    response = await client.put("/api/settings/ingestion", json=payload, headers=headers)
    assert response.status_code == 422
    fields = response.json()["error"]["details"]["fields"]
    assert fields[field]["code"] == code
    assert (
        ingestion((await client.get("/api/settings")).json())["quality_threshold"]["source"]
        == "default"
    )


async def test_writes_require_a_session_and_csrf(client: httpx.AsyncClient, login) -> None:
    csrf = (await client.get("/api/auth/csrf")).json()["csrf_token"]

    anonymous = await client.put(
        "/api/settings/ingestion",
        json=VALID_UPDATE,
        headers={"X-CSRF-Token": csrf},
    )
    assert anonymous.status_code == 401
    assert anonymous.json()["error"]["code"] == "auth.unauthenticated"

    assert (await login(client)).status_code == 200
    without_csrf = await client.put("/api/settings/ingestion", json=VALID_UPDATE)
    assert without_csrf.status_code == 403
    assert without_csrf.json()["error"]["code"] == "auth.csrf_invalid"

    wrong_csrf = await client.put(
        "/api/settings/ingestion",
        json=VALID_UPDATE,
        headers={"X-CSRF-Token": "not-a-valid-token"},
    )
    assert wrong_csrf.status_code == 403
    assert wrong_csrf.json()["error"]["code"] == "auth.csrf_invalid"

    delete_without_csrf = await client.delete("/api/settings/ingestion")
    assert delete_without_csrf.status_code == 403


async def test_invalid_stored_override_is_ignored_with_a_warning(
    client: httpx.AsyncClient,
    login,
    database: Database,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async with database.session() as session:
        session.add(
            SystemConfig(
                key="settings.ingestion.quality_threshold",
                value="not-a-number",
            )
        )
        session.add(
            SystemConfig(
                key="settings.ingestion.formula_enrichment",
                value="not-a-boolean",
            )
        )
        await session.commit()

    assert (await login(client)).status_code == 200
    with caplog.at_level("WARNING"):
        body = ingestion((await client.get("/api/settings")).json())

    assert body["quality_threshold"]["effective"] == 0.5
    assert body["quality_threshold"]["source"] == "default"
    assert body["formula_enrichment"]["effective"] is True
    assert body["formula_enrichment"]["source"] == "default"
    assert any(
        "settings.ingestion.quality_threshold" in record.getMessage()
        and "invalid" in record.getMessage()
        for record in caplog.records
    ) or any(
        "settings.ingestion.quality_threshold" in str(record.__dict__)
        and record.levelname == "WARNING"
        for record in caplog.records
    )


THRESHOLD_TEXT = (
    "Une liste chainee stocke des noeuds relies les uns aux autres et permet "
    "un parcours lineaire de la structure de donnees."
)


def threshold_document():
    from atlas.conversion import ConvertedDocument, ConvertedPage

    return ConvertedDocument(
        pages=[
            ConvertedPage(
                page_number=1,
                markdown=THRESHOLD_TEXT,
                text=THRESHOLD_TEXT,
            )
        ]
    )


async def test_the_saved_threshold_applies_to_the_next_job_without_a_restart(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    assert (
        await client.put(
            "/api/settings/ingestion",
            json={
                "formula_enrichment": True,
                "llamaparse_fallback_enabled": True,
                "quality_threshold": 0.99,
            },
            headers=headers,
        )
    ).status_code == 200
    created = (await upload_source(client, headers, filename="ada_sample.pdf")).json()

    from atlas.worker import Worker
    from tests.fakes import FakeConverter

    converter = FakeConverter(threshold_document())
    worker = Worker(
        settings,
        database,
        worker_id="runtime-settings-test",
        converter=converter,
    )
    assert await worker.run_once() is True

    pages = (await client.get(f"/api/sources/{created['id']}/pages")).json()["items"]
    assert 0.5 < pages[0]["quality_score"] < 0.99
    assert pages[0]["quality_status"] == "failed"

    async with database.session() as session:
        from atlas.models import Job

        job = await session.get(Job, created["job"]["id"])
        assert job is not None
        assert job.payload["settings_snapshot"]["quality_threshold"] == 0.99

    assert (
        await client.put(
            "/api/settings/ingestion",
            json={
                "formula_enrichment": True,
                "llamaparse_fallback_enabled": True,
                "quality_threshold": 0.5,
            },
            headers=headers,
        )
    ).status_code == 200
    assert (
        await client.post(f"/api/sources/{created['id']}/reingest", headers=headers)
    ).status_code == 202
    assert await worker.run_once() is True

    pages = (await client.get(f"/api/sources/{created['id']}/pages")).json()["items"]
    assert pages[0]["quality_status"] == "pass"


async def test_a_retried_job_keeps_its_captured_snapshot(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    assert (
        await client.put(
            "/api/settings/ingestion",
            json={
                "formula_enrichment": True,
                "llamaparse_fallback_enabled": True,
                "quality_threshold": 0.99,
            },
            headers=headers,
        )
    ).status_code == 200
    created = (await upload_source(client, headers)).json()

    from atlas.models import Job, utcnow
    from atlas.worker import Worker
    from tests.fakes import FakeConverter

    converter = FakeConverter(error=RuntimeError("first attempt failed"))
    worker = Worker(
        settings,
        database,
        worker_id="runtime-settings-retry-test",
        converter=converter,
    )
    assert await worker.run_once() is True

    async with database.session() as session:
        stored = await session.get(Job, created["job"]["id"])
        assert stored is not None
        assert stored.status == "queued"
        assert stored.payload["settings_snapshot"]["quality_threshold"] == 0.99
        stored.run_after = utcnow()
        await session.commit()

    assert (
        await client.put(
            "/api/settings/ingestion",
            json={
                "formula_enrichment": True,
                "llamaparse_fallback_enabled": True,
                "quality_threshold": 0.5,
            },
            headers=headers,
        )
    ).status_code == 200

    converter.error = None
    converter.document = threshold_document()
    assert await worker.run_once() is True

    pages = (await client.get(f"/api/sources/{created['id']}/pages")).json()["items"]
    assert pages[0]["quality_status"] == "failed"

    async with database.session() as session:
        stored = await session.get(Job, created["job"]["id"])
        assert stored is not None
        assert stored.payload["settings_snapshot"]["quality_threshold"] == 0.99


async def test_disabled_fallback_does_not_call_llamaparse_even_with_a_key(
    client: httpx.AsyncClient, login, settings, database: Database
) -> None:
    headers = await authenticate(client, login)
    assert (
        await client.put(
            "/api/settings/ingestion",
            json={
                "formula_enrichment": True,
                "llamaparse_fallback_enabled": False,
                "quality_threshold": 0.5,
            },
            headers=headers,
        )
    ).status_code == 200
    created = (await upload_source(client, headers, sensitivity="course")).json()

    from atlas.llamaparse import LlamaParseClient
    from atlas.worker import Worker
    from tests.fakes import FakeConverter
    from tests.test_ingestion import FakeLlamaParse, low_quality_document, with_llamaparse_key

    fake = FakeLlamaParse()
    worker = Worker(
        settings,
        database,
        worker_id="runtime-settings-fallback-test",
        converter=FakeConverter(low_quality_document()),
        llamaparse=LlamaParseClient(with_llamaparse_key(settings), transport=fake.transport),
    )
    assert await worker.run_once() is True

    assert fake.requests == []
    pages = (await client.get(f"/api/sources/{created['id']}/pages")).json()["items"]
    assert pages[1]["engine"] == "docling"
    assert pages[1]["quality_status"] == "failed"


def test_llamaparse_fallback_requires_both_the_key_and_the_enabled_flag(
    settings,
) -> None:
    from atlas.llamaparse import LlamaParseClient
    from tests.test_ingestion import with_llamaparse_key

    keyed = with_llamaparse_key(settings)
    assert LlamaParseClient(keyed).configured is True

    disabled = keyed.model_copy(update={"llamaparse_fallback_enabled": False})
    assert LlamaParseClient(disabled).configured is False

    unkeyed = settings.model_copy(update={"llama_cloud_api_key": None})
    assert LlamaParseClient(unkeyed).configured is False


def test_formula_enrichment_reaches_the_docling_pipeline(settings, monkeypatch) -> None:
    import docling.datamodel.pipeline_options as pipeline_options
    import docling.document_converter as document_converter
    from docling.datamodel.base_models import InputFormat

    from atlas.conversion import DoclingConverter

    captured: dict[str, Any] = {}

    class FakePdfPipelineOptions:
        def __init__(self) -> None:
            self.do_formula_enrichment = None

    class FakePdfFormatOption:
        def __init__(self, pipeline_options=None) -> None:
            self.pipeline_options = pipeline_options

    class FakeDocumentConverter:
        def __init__(self, format_options=None) -> None:
            captured["format_options"] = format_options

    monkeypatch.setattr(pipeline_options, "PdfPipelineOptions", FakePdfPipelineOptions)
    monkeypatch.setattr(document_converter, "PdfFormatOption", FakePdfFormatOption)
    monkeypatch.setattr(document_converter, "DocumentConverter", FakeDocumentConverter)

    DoclingConverter(settings, formula_enrichment=False)._build_converter()

    pipeline = captured["format_options"][InputFormat.PDF].pipeline_options
    assert pipeline.do_formula_enrichment is False


async def test_a_missing_body_returns_a_structured_error(client: httpx.AsyncClient, login) -> None:
    headers = await authenticate(client, login)
    response = await client.put("/api/settings/ingestion", headers=headers)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "settings.invalid"
    assert error["details"]["fields"]["body"]["code"] == "settings.field.body"
