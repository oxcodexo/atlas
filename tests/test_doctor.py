from __future__ import annotations

import httpx

from tests.conftest import FakeUpstream


async def _run_doctor(client: httpx.AsyncClient, login) -> httpx.Response:
    login_response = await login(client)
    assert login_response.status_code == 200
    csrf_token = login_response.json()["csrf_token"]
    return await client.post(
        "/api/system/doctor",
        headers={"X-CSRF-Token": csrf_token},
    )


async def test_doctor_passes_every_check_and_pins_models_and_dimension(
    client: httpx.AsyncClient, login, fake_upstream: FakeUpstream
) -> None:
    response = await _run_doctor(client, login)
    assert response.status_code == 200
    body = response.json()

    run = body["run"]
    assert run["status"] == "passed"
    assert run["finished_at"].endswith("Z")
    checks = {check["key"]: check for check in run["checks"]}
    assert set(checks) == {"chat", "tool_call", "json", "embedding", "dimension"}
    for check in checks.values():
        assert check["status"] == "pass", check
        assert check["message"]
        assert check["code"].startswith("doctor.")
        assert check["params"] == {} or isinstance(check["params"], dict)
        assert check["blocked"] is False
        assert check["technical_detail"] is None
        assert check["model"]
        assert check["latency_ms"] >= 0

    assert checks["chat"]["model"] == "openai/gpt-4o-mini"
    assert checks["tool_call"]["model"] == "openai/gpt-4o-mini"
    assert checks["json"]["model"] == "openai/gpt-4o-mini"
    assert checks["embedding"]["model"] == "openai/text-embedding-3-small"
    assert checks["embedding"]["dimension"] == 3
    assert checks["dimension"]["dimension"] == 3

    assert body["pinned"] == {
        "chat_model": "openai/gpt-4o-mini",
        "embedding_model": "openai/text-embedding-3-small",
        "embedding_dimension": 3,
        "run_id": run["id"],
        "checked_at": run["finished_at"],
    }

    latest = (await client.get("/api/system/doctor")).json()
    assert latest["run"]["id"] == run["id"]
    assert latest["pinned"]["embedding_dimension"] == 3

    # The doctor only talks to the configured 9Router endpoint; there is no
    # fallback host or second provider path.
    assert {request.url.host for request in fake_upstream.requests} == {"router"}
    paths = [request.url.path for request in fake_upstream.requests]
    assert paths.count("/v1/chat/completions") == 3
    assert paths.count("/v1/embeddings") == 1
    assert len(fake_upstream.chat_requests) == 3
    assert all(body.get("stream") is False for body in fake_upstream.chat_requests)
    assert len(fake_upstream.embedding_requests) == 1
    assert "stream" not in fake_upstream.embedding_requests[0]
    assert all(
        request.headers.get("Authorization") == "Bearer router-test-key"
        for request in fake_upstream.requests
        if request.url.path.startswith("/v1/")
    )


async def test_doctor_reports_the_model_that_actually_answered(
    client: httpx.AsyncClient, login, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.chat_response_model = "router/chat-alias"
    fake_upstream.embedding_response_model = "router/embedding-alias"

    body = (await _run_doctor(client, login)).json()
    checks = _checks(body)
    for key in ("chat", "tool_call", "json"):
        assert checks[key]["model"] == "router/chat-alias"
    for key in ("embedding", "dimension"):
        assert checks[key]["model"] == "router/embedding-alias"

    # The pin records the configured IDs, not the router's runtime alias.
    assert body["pinned"]["chat_model"] == "openai/gpt-4o-mini"
    assert body["pinned"]["embedding_model"] == "openai/text-embedding-3-small"


async def test_doctor_has_no_run_before_the_first_check(client: httpx.AsyncClient, login) -> None:
    assert (await login(client)).status_code == 200

    response = await client.get("/api/system/doctor")
    assert response.status_code == 200
    assert response.json() == {"run": None, "pinned": None}


def _checks(body: dict) -> dict[str, dict]:
    return {check["key"]: check for check in body["run"]["checks"]}


async def test_doctor_reports_authentication_failure_and_does_not_pin(
    client: httpx.AsyncClient, login, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.router_api_status = 401

    body = (await _run_doctor(client, login)).json()
    assert body["run"]["status"] == "failed"
    checks = _checks(body)
    assert {check["status"] for check in checks.values()} == {"fail"}
    assert {check["code"] for check in checks.values()} == {"router_auth_failed"}
    assert {check["params"]["http_status"] for check in checks.values()} == {401}
    assert checks["chat"]["blocked"] is False
    assert all(check["blocked"] is True for key, check in checks.items() if key != "chat")
    assert "ATLAS_ROUTER_API_KEY" in checks["chat"]["message"]
    assert body["pinned"] is None


async def test_doctor_reports_unreachable_router_and_does_not_pin(
    client: httpx.AsyncClient, login, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.raise_connection = True

    body = (await _run_doctor(client, login)).json()
    assert body["run"]["status"] == "failed"
    checks = _checks(body)
    assert {check["status"] for check in checks.values()} == {"fail"}
    assert {check["code"] for check in checks.values()} == {"router_unreachable"}
    assert {check["params"]["router_url"] for check in checks.values()} == {
        "http://router:20128/v1"
    }
    assert checks["chat"]["blocked"] is False
    assert all(check["blocked"] is True for key, check in checks.items() if key != "chat")
    assert "unreachable" in checks["chat"]["message"]
    assert body["pinned"] is None


async def test_doctor_reports_a_router_timeout_and_does_not_pin(
    client: httpx.AsyncClient, login, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.raise_timeout = True

    body = (await _run_doctor(client, login)).json()
    assert body["run"]["status"] == "failed"
    checks = _checks(body)
    assert {check["status"] for check in checks.values()} == {"fail"}
    assert {check["code"] for check in checks.values()} == {"router_timeout"}
    assert all(check["params"]["timeout_seconds"] > 0 for check in checks.values())
    assert checks["chat"]["blocked"] is False
    assert all(check["blocked"] is True for key, check in checks.items() if key != "chat")
    assert "did not respond" in checks["chat"]["message"]
    assert body["pinned"] is None


async def test_doctor_reports_a_chat_http_failure(
    client: httpx.AsyncClient, login, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.chat_status = 500

    body = (await _run_doctor(client, login)).json()
    checks = _checks(body)
    assert checks["chat"]["status"] == "fail"
    assert checks["chat"]["code"] == "chat_failed"
    assert checks["chat"]["params"] == {"http_status": 500}
    assert "HTTP 500" in checks["chat"]["message"]
    assert "erreur simulée" not in checks["chat"]["message"]
    assert "erreur simulée" in checks["chat"]["technical_detail"]
    assert checks["chat"]["blocked"] is False
    assert checks["tool_call"]["status"] == "pass"
    assert checks["json"]["status"] == "pass"
    assert checks["embedding"]["status"] == "pass"
    assert checks["dimension"]["status"] == "pass"
    assert body["pinned"] is None


async def test_doctor_reports_a_tool_call_http_failure(
    client: httpx.AsyncClient, login, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.tool_status = 503

    body = (await _run_doctor(client, login)).json()
    checks = _checks(body)
    assert checks["tool_call"]["status"] == "fail"
    assert checks["tool_call"]["code"] == "tool_failed"
    assert checks["tool_call"]["params"] == {"http_status": 503}
    assert "HTTP 503" in checks["tool_call"]["message"]
    assert checks["tool_call"]["technical_detail"]
    assert checks["json"]["status"] == "pass"
    assert body["pinned"] is None


async def test_doctor_reports_a_json_http_failure(
    client: httpx.AsyncClient, login, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.json_status = 500

    body = (await _run_doctor(client, login)).json()
    checks = _checks(body)
    assert checks["json"]["status"] == "fail"
    assert checks["json"]["code"] == "json_failed"
    assert checks["json"]["params"] == {"http_status": 500}
    assert "HTTP 500" in checks["json"]["message"]
    assert checks["json"]["technical_detail"]
    assert checks["embedding"]["status"] == "pass"
    assert body["pinned"] is None


async def test_doctor_reports_an_embedding_http_failure(
    client: httpx.AsyncClient, login, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.embedding_status = 502

    body = (await _run_doctor(client, login)).json()
    checks = _checks(body)
    assert checks["embedding"]["status"] == "fail"
    assert checks["embedding"]["code"] == "embedding_failed"
    assert checks["embedding"]["params"] == {"http_status": 502}
    assert "HTTP 502" in checks["embedding"]["message"]
    assert checks["embedding"]["technical_detail"]
    assert checks["dimension"]["status"] == "fail"
    assert checks["dimension"]["code"] == "dimension_unverified"
    assert body["pinned"] is None


async def test_doctor_reports_an_empty_chat_response(
    client: httpx.AsyncClient, login, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.chat_content = None

    body = (await _run_doctor(client, login)).json()
    checks = _checks(body)
    assert checks["chat"]["status"] == "fail"
    assert checks["chat"]["code"] == "chat_empty"
    assert checks["tool_call"]["status"] == "pass"
    assert checks["json"]["status"] == "pass"
    assert checks["embedding"]["status"] == "pass"
    assert checks["dimension"]["status"] == "pass"
    assert body["pinned"] is None


async def test_doctor_reports_missing_tool_support(
    client: httpx.AsyncClient, login, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.tool_mode = "missing"

    body = (await _run_doctor(client, login)).json()
    checks = _checks(body)
    assert checks["chat"]["status"] == "pass"
    assert checks["tool_call"]["status"] == "fail"
    assert checks["tool_call"]["code"] == "tool_missing"
    assert "tool calling" in checks["tool_call"]["message"]
    assert checks["json"]["status"] == "pass"
    assert checks["embedding"]["status"] == "pass"
    assert checks["dimension"]["status"] == "pass"
    assert body["pinned"] is None


async def test_doctor_reports_invalid_tool_arguments(
    client: httpx.AsyncClient, login, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.tool_mode = "invalid_arguments"

    body = (await _run_doctor(client, login)).json()
    checks = _checks(body)
    assert checks["tool_call"]["status"] == "fail"
    assert checks["tool_call"]["code"] == "tool_invalid_arguments"
    assert checks["json"]["status"] == "pass"
    assert body["pinned"] is None


async def test_doctor_reports_invalid_json(
    client: httpx.AsyncClient, login, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.json_mode = "invalid"

    body = (await _run_doctor(client, login)).json()
    checks = _checks(body)
    assert checks["chat"]["status"] == "pass"
    assert checks["tool_call"]["status"] == "pass"
    assert checks["json"]["status"] == "fail"
    assert checks["json"]["code"] == "json_invalid"
    assert "valid JSON" in checks["json"]["message"]
    assert checks["embedding"]["status"] == "pass"
    assert checks["dimension"]["status"] == "pass"
    assert body["pinned"] is None


async def test_doctor_reports_unsupported_strict_json(
    client: httpx.AsyncClient, login, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.json_mode = "unsupported"

    body = (await _run_doctor(client, login)).json()
    checks = _checks(body)
    assert checks["json"]["status"] == "fail"
    assert checks["json"]["code"] == "json_unsupported"
    assert checks["json"]["params"] == {"http_status": 400}
    assert "HTTP 400" in checks["json"]["message"]
    assert "json_schema" in checks["json"]["message"]
    assert checks["json"]["technical_detail"]
    assert body["pinned"] is None


async def test_doctor_reports_invalid_embeddings_and_unverified_dimension(
    client: httpx.AsyncClient, login, fake_upstream: FakeUpstream
) -> None:
    fake_upstream.embedding_mode = "empty"

    body = (await _run_doctor(client, login)).json()
    checks = _checks(body)
    assert checks["chat"]["status"] == "pass"
    assert checks["tool_call"]["status"] == "pass"
    assert checks["json"]["status"] == "pass"
    assert checks["embedding"]["status"] == "fail"
    assert checks["embedding"]["code"] == "embedding_invalid"
    assert checks["embedding"]["dimension"] is None
    assert checks["dimension"]["status"] == "fail"
    assert checks["dimension"]["code"] == "dimension_unverified"
    assert body["pinned"] is None


async def test_doctor_reports_dimension_mismatch_and_keeps_the_pinned_dimension(
    client: httpx.AsyncClient, login, fake_upstream: FakeUpstream
) -> None:
    first = (await _run_doctor(client, login)).json()
    assert first["run"]["status"] == "passed"
    assert first["pinned"]["embedding_dimension"] == 3

    fake_upstream.embedding_dimension = 4
    second = (await _run_doctor(client, login)).json()
    checks = _checks(second)
    assert checks["embedding"]["status"] == "pass"
    assert checks["embedding"]["dimension"] == 4
    assert checks["dimension"]["status"] == "fail"
    assert checks["dimension"]["code"] == "dimension_mismatch"
    assert checks["dimension"]["params"] == {
        "observed_dimension": 4,
        "expected_dimension": 3,
    }
    assert "3" in checks["dimension"]["message"]
    assert "4" in checks["dimension"]["message"]
    assert second["run"]["status"] == "failed"
    assert second["pinned"]["embedding_dimension"] == 3
    assert second["pinned"]["run_id"] == first["run"]["id"]

    latest = (await client.get("/api/system/doctor")).json()
    assert latest["run"]["id"] == second["run"]["id"]
    assert latest["pinned"]["embedding_dimension"] == 3


async def test_doctor_enforces_an_explicit_embedding_dimension(
    client: httpx.AsyncClient, login, settings, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "embedding_dimension", 4)

    body = (await _run_doctor(client, login)).json()
    checks = _checks(body)
    assert checks["embedding"]["dimension"] == 3
    assert checks["dimension"]["status"] == "fail"
    assert checks["dimension"]["code"] == "dimension_mismatch"
    assert checks["dimension"]["params"] == {
        "observed_dimension": 3,
        "expected_dimension": 4,
    }
    assert "3" in checks["dimension"]["message"]
    assert "4" in checks["dimension"]["message"]
    assert body["pinned"] is None


async def test_doctor_accepts_a_matching_explicit_embedding_dimension(
    client: httpx.AsyncClient, login, settings, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "embedding_dimension", 3)

    body = (await _run_doctor(client, login)).json()
    assert body["run"]["status"] == "passed"
    assert body["pinned"]["embedding_dimension"] == 3


async def test_doctor_reports_an_embedding_model_change_without_repinning(
    client: httpx.AsyncClient, login, settings, monkeypatch
) -> None:
    first = (await _run_doctor(client, login)).json()
    assert first["run"]["status"] == "passed"
    assert first["pinned"]["embedding_model"] == "openai/text-embedding-3-small"

    monkeypatch.setattr(settings, "embedding_model", "openai/text-embedding-3-large")

    second = (await _run_doctor(client, login)).json()
    checks = _checks(second)
    assert checks["embedding"]["status"] == "pass"
    assert checks["dimension"]["status"] == "fail"
    assert checks["dimension"]["code"] == "embedding_model_changed"
    assert checks["dimension"]["params"] == {
        "configured_model": "openai/text-embedding-3-large",
        "pinned_model": "openai/text-embedding-3-small",
    }
    assert "openai/text-embedding-3-large" in checks["dimension"]["message"]
    assert "openai/text-embedding-3-small" in checks["dimension"]["message"]
    assert second["run"]["status"] == "failed"
    assert second["pinned"]["embedding_model"] == "openai/text-embedding-3-small"
    assert second["pinned"]["embedding_dimension"] == 3
    assert second["pinned"]["run_id"] == first["run"]["id"]


async def test_doctor_requires_login(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/system/doctor")).status_code == 401


async def test_doctor_run_requires_csrf(client: httpx.AsyncClient, login) -> None:
    assert (await login(client)).status_code == 200

    response = await client.post("/api/system/doctor")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "auth.csrf_invalid"
