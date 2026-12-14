from __future__ import annotations

import httpx
from sqlalchemy import select

from atlas.db import Database
from atlas.models import UsageEvent
from atlas.usage import extract_usage
from tests.test_drafting import drafting_body, publish_source
from tests.test_quiz_attempts import create_quiz
from tests.test_sources import authenticate


def test_extract_usage_reads_tokens_model_latency_and_router_cost() -> None:
    record = extract_usage(
        {
            "id": "chatcmpl-usage",
            "model": "openai/gpt-4o-mini",
            "usage": {
                "prompt_tokens": 120,
                "completion_tokens": 30,
                "total_tokens": 150,
                "cost": 0.0021,
            },
        },
        fallback_model="fallback-model",
        latency_ms=87,
    )

    assert record is not None
    assert record.model == "openai/gpt-4o-mini"
    assert record.prompt_tokens == 120
    assert record.completion_tokens == 30
    assert record.total_tokens == 150
    assert record.estimated_cost_usd == 0.0021
    assert record.request_id == "chatcmpl-usage"


def test_extract_usage_omits_cost_when_the_router_does_not_provide_it() -> None:
    record = extract_usage(
        {
            "model": "openai/gpt-4o-mini",
            "usage": {"prompt_tokens": 1, "completion_tokens": 2},
        },
        fallback_model="fallback-model",
        latency_ms=4,
    )

    assert record is not None
    assert record.total_tokens == 3
    assert record.estimated_cost_usd is None


async def test_drafting_records_usage_and_exposes_it_on_the_system_api(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    headers = await authenticate(client, login)
    await publish_source(app, database)
    fake_upstream.drafting_content = drafting_body()
    fake_upstream.chat_usage = {
        "prompt_tokens": 100,
        "completion_tokens": 50,
        "total_tokens": 150,
        "cost": 0.0035,
    }

    response = await client.post(
        "/api/wiki/concepts/draft",
        json={"course": "ada", "topic": "Récursion"},
        headers=headers,
    )
    assert response.status_code == 201, response.text

    async with database.session() as session:
        events = list(await session.scalars(select(UsageEvent)))
    assert len(events) == 1
    event = events[0]
    assert event.actor == "student"
    assert event.task == "drafting.generate"
    assert event.model == "openai/gpt-4o-mini"
    assert event.prompt_tokens == 100
    assert event.completion_tokens == 50
    assert event.total_tokens == 150
    assert event.estimated_cost_usd is not None
    assert float(event.estimated_cost_usd) == 0.0035
    assert event.latency_ms >= 0

    usage = await client.get("/api/system/usage", headers=headers)
    assert usage.status_code == 200, usage.text
    body = usage.json()
    assert body["summary"]["calls"] == 1
    assert body["summary"]["total_tokens"] == 150
    assert body["summary"]["estimated_cost_usd"] == 0.0035
    assert body["items"][0]["task"] == "drafting.generate"


async def test_quiz_generation_records_usage(
    client: httpx.AsyncClient,
    login,
    app,
    database: Database,
    fake_upstream,
) -> None:
    fake_upstream.chat_usage = {
        "prompt_tokens": 200,
        "completion_tokens": 80,
        "total_tokens": 280,
    }
    await create_quiz(client, login, app, database, fake_upstream)

    async with database.session() as session:
        events = list(await session.scalars(select(UsageEvent)))
    assert [event.task for event in events] == ["quiz.generate"]
    assert events[0].total_tokens == 280
    assert events[0].estimated_cost_usd is None
