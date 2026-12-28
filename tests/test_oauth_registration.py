"""OAuth client onboarding: registration, metadata documents, and loopback redirects."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import httpx2
import pytest
from sqlalchemy import func, select

from atlas.config import Settings
from atlas.db import Database
from atlas.models import AuditLog, OAuthClient
from atlas.oauth_clients import ClientMetadataFetcher
from tests.test_friend_mcp import friend_client, issue_friend_key, post_jsonrpc
from tests.test_oauth import hidden_fields, pkce

CIMD_URL = "https://app.example/oauth/client.json"
PUBLIC_IP = "93.184.216.34"


@pytest.fixture
async def http(app: Any) -> AsyncIterator[httpx2.AsyncClient]:
    app.state.oauth_limiter.reset()
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


class FakeWeb:
    """DNS and HTTPS as the metadata fetcher sees them."""

    def __init__(self, app: Any) -> None:
        self.hosts: dict[str, list[str]] = {"app.example": [PUBLIC_IP]}
        self.requests: list[httpx.Request] = []
        self.response: httpx.Response | None = None
        self.document: dict[str, Any] = {
            "client_id": CIMD_URL,
            "client_name": "Metadata app",
            "redirect_uris": ["https://app.example/callback"],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        }
        app.state.client_metadata = ClientMetadataFetcher(
            resolve=self.resolve, transport=httpx.MockTransport(self.handle)
        )

    async def resolve(self, host: str) -> list[str]:
        return self.hosts.get(host, [])

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.response or httpx.Response(200, json=self.document)


@pytest.fixture
def web(app: Any) -> FakeWeb:
    return FakeWeb(app)


def params(client_id: str, redirect_uri: str, challenge: str, **extra: str) -> dict[str, str]:
    return {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": "s1",
        **extra,
    }


async def connect(
    http: httpx2.AsyncClient,
    client_id: str,
    redirect_uri: str,
    key: str,
    *,
    secret: str | None = None,
    **extra: str,
) -> dict[str, Any]:
    """Authorize, consent, approve, and exchange the code."""
    verifier, challenge = pkce()
    page = await http.get("/authorize", params=params(client_id, redirect_uri, challenge, **extra))
    assert page.status_code == 200, page.text
    review = await http.post("/consent", data={**hidden_fields(page.text), "api_key": key})
    assert review.status_code == 200, review.text
    done = await http.post("/consent", data={**hidden_fields(review.text), "decision": "approve"})
    assert done.status_code == 303, done.text
    assert done.headers["location"].startswith(redirect_uri)
    code = parse_qs(urlsplit(done.headers["location"]).query)["code"][0]
    form = {
        "grant_type": "authorization_code",
        "client_id": client_id,
        "code": code,
        "redirect_uri": redirect_uri,
        "code_verifier": verifier,
    }
    if secret:
        form["client_secret"] = secret
    response = await http.post("/token", data=form)
    assert response.status_code == 200, response.text
    return response.json()


async def register(http: httpx2.AsyncClient, **body: Any) -> httpx2.Response:
    return await http.post("/register", json=body)


async def client_count(database: Database) -> int:
    async with database.session() as session:
        return await session.scalar(select(func.count()).select_from(OAuthClient)) or 0


async def test_metadata_advertises_registration(
    http: httpx2.AsyncClient, settings: Settings
) -> None:
    meta = (await http.get("/.well-known/oauth-authorization-server")).json()
    assert meta["registration_endpoint"] == f"{settings.auth_origin}/register"
    assert meta["client_id_metadata_document_supported"] is True
    assert "none" in meta["token_endpoint_auth_methods_supported"]


@pytest.mark.parametrize(
    ("registered", "presented"),
    [
        # ChatGPT and Claude web connectors use a fixed https callback.
        (
            "https://chatgpt.com/connector_platform_oauth_redirect",
            "https://chatgpt.com/connector_platform_oauth_redirect",
        ),
        (
            "https://claude.ai/api/mcp/auth_callback",
            "https://claude.ai/api/mcp/auth_callback",
        ),
        # Claude Code and OpenCode listen on a fresh loopback port each time.
        ("http://localhost:3000/callback", "http://localhost:53211/callback"),
        ("http://127.0.0.1/mcp/oauth/callback", "http://127.0.0.1:19876/mcp/oauth/callback"),
        ("http://[::1]:1/callback", "http://[::1]:49000/callback"),
        ("https://grok.com/oauth/callback", "https://grok.com/oauth/callback"),
    ],
)
async def test_dynamically_registered_clients_onboard_end_to_end(
    app: Any,
    http: httpx2.AsyncClient,
    database: Database,
    settings: Settings,
    registered: str,
    presented: str,
) -> None:
    _, key = await issue_friend_key(database)
    # Discovery starts from the 401 challenge.
    challenged = await post_jsonrpc(app, "/mcp")
    match = re.search(r'resource_metadata="([^"]+)"', challenged.headers["www-authenticate"])
    assert match
    resource = (await http.get(urlsplit(match[1]).path)).json()
    assert resource["resource"] == f"{settings.mcp_origin}/mcp"

    created = await register(
        http,
        client_name="Real client",
        redirect_uris=[registered],
        grant_types=["authorization_code", "refresh_token"],
        response_types=["code"],
        token_endpoint_auth_method="none",
    )
    assert created.status_code == 201, created.text
    client_id = created.json()["client_id"]
    assert "client_secret" not in created.json()

    scope = " ".join([*resource["scopes_supported"], "offline_access"])
    tokens = await connect(
        http, client_id, presented, key, resource=resource["resource"], scope=scope
    )
    refreshed = await http.post(
        "/token",
        data={
            "grant_type": "refresh_token",
            "client_id": client_id,
            "refresh_token": tokens["refresh_token"],
            "resource": resource["resource"],
        },
    )
    assert refreshed.status_code == 200, refreshed.text
    async with friend_client(app, refreshed.json()["access_token"]) as client:
        assert len((await client.list_tools()).tools) == 5


async def test_direct_bearer_clients_need_no_registration(app: Any, database: Database) -> None:
    _, key = await issue_friend_key(database)
    async with friend_client(app, key) as client:
        assert len((await client.list_tools()).tools) == 5


@pytest.mark.parametrize(
    "presented",
    [
        "http://localhost:5000/other",
        "http://127.0.0.1:5000/callback",
        "https://localhost:5000/callback",
        "http://localhost.evil.example:5000/callback",
        "http://user@localhost:5000/callback",
        "http://localhost:99999/callback",
    ],
)
async def test_only_the_loopback_port_may_vary(http: httpx2.AsyncClient, presented: str) -> None:
    created = await register(
        http,
        redirect_uris=["http://localhost:3000/callback"],
        token_endpoint_auth_method="none",
    )
    response = await http.get(
        "/authorize", params=params(created.json()["client_id"], presented, pkce()[1])
    )
    assert response.status_code == 400
    assert "location" not in response.headers


async def test_confidential_registration_gets_a_hashed_secret(
    http: httpx2.AsyncClient, database: Database
) -> None:
    _, key = await issue_friend_key(database)
    redirect = "https://server.example/cb"
    created = await register(
        http, redirect_uris=[redirect], token_endpoint_auth_method="client_secret_post"
    )
    body = created.json()
    assert body["client_secret_expires_at"] == 0
    async with database.session() as session:
        stored = await session.scalar(select(OAuthClient))
        rows = list(await session.scalars(select(AuditLog)))
    assert stored is not None and stored.secret_hash != body["client_secret"]
    event = next(r for r in rows if r.action == "oauth.client_register")
    assert body["client_secret"] not in json.dumps(event.details)
    await connect(http, body["client_id"], redirect, key, secret=body["client_secret"])


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ({}, "invalid_redirect_uri"),
        ({"redirect_uris": ["http://evil.example/cb"]}, "invalid_redirect_uri"),
        ({"redirect_uris": ["https://*.example.com/cb"]}, "invalid_redirect_uri"),
        ({"redirect_uris": ["https://a.example/*"]}, "invalid_redirect_uri"),
        ({"redirect_uris": ["https://a.example/cb#x"]}, "invalid_redirect_uri"),
        ({"redirect_uris": ["javascript:alert(1)"]}, "invalid_redirect_uri"),
        ({"redirect_uris": ["https://a.example/cb"] * 11}, "invalid_redirect_uri"),
        ({"client_name": "x" * 121}, "invalid_client_metadata"),
        ({"client_name": 7}, "invalid_client_metadata"),
        ({"grant_types": ["client_credentials"]}, "invalid_client_metadata"),
        ({"response_types": ["token"]}, "invalid_client_metadata"),
        ({"token_endpoint_auth_method": "private_key_jwt"}, "invalid_client_metadata"),
    ],
)
async def test_invalid_registrations_are_rejected(
    http: httpx2.AsyncClient, database: Database, body: dict[str, Any], error: str
) -> None:
    if body and "redirect_uris" not in body:
        body = {**body, "redirect_uris": ["https://a.example/cb"]}
    response = await register(http, **body)
    assert response.status_code == 400
    assert response.json()["error"] == error
    assert await client_count(database) == 0


async def test_registration_is_size_and_rate_limited(
    http: httpx2.AsyncClient, database: Database, settings: Settings
) -> None:
    huge = await register(http, redirect_uris=["https://a.example/cb"], padding="x" * 20_000)
    assert huge.status_code == 413
    statuses = [
        (await register(http, redirect_uris=["https://a.example/cb"])).status_code
        for _ in range(settings.oauth_register_max_attempts + 2)
    ]
    assert statuses[-1] == 429
    assert await client_count(database) <= settings.oauth_register_max_attempts


async def test_metadata_document_client_onboards_and_is_cached(
    app: Any, http: httpx2.AsyncClient, database: Database, web: FakeWeb
) -> None:
    _, key = await issue_friend_key(database)
    page = await http.get(
        "/authorize", params=params(CIMD_URL, "https://app.example/callback", pkce()[1])
    )
    assert "Metadata app" in page.text and "app.example" in page.text
    # Looking at the consent page stores nothing.
    assert await client_count(database) == 0

    tokens = await connect(http, CIMD_URL, "https://app.example/callback", key)
    await connect(http, CIMD_URL, "https://app.example/callback", key)
    assert await client_count(database) == 1
    assert len(web.requests) == 1
    request = web.requests[0]
    # Connects to the checked address, verifying TLS against the real name.
    assert request.url.host == PUBLIC_IP
    assert request.headers["host"] == "app.example"
    assert request.extensions["sni_hostname"] == "app.example"
    assert (
        await post_jsonrpc(
            app, "/mcp", headers={"Authorization": f"Bearer {tokens['access_token']}"}
        )
    ).status_code == 200


@pytest.mark.parametrize(
    "addresses",
    [
        ["127.0.0.1"],
        ["10.1.2.3"],
        ["192.168.0.10"],
        ["169.254.169.254"],
        ["100.64.0.1"],
        ["0.0.0.0"],
        ["224.0.0.1"],
        ["::1"],
        ["fe80::1%eth0"],
        ["fd00:ec2::254"],
        ["::ffff:127.0.0.1"],
        ["::ffff:169.254.169.254"],
        ["64:ff9b::a9fe:a9fe"],
        ["2002:7f00:1::"],
        [PUBLIC_IP, "127.0.0.1"],
        [],
    ],
)
async def test_metadata_fetch_refuses_non_public_addresses(
    http: httpx2.AsyncClient, web: FakeWeb, addresses: list[str]
) -> None:
    web.hosts["app.example"] = addresses
    response = await http.get(
        "/authorize", params=params(CIMD_URL, "https://app.example/callback", pkce()[1])
    )
    assert response.status_code == 400
    assert "location" not in response.headers
    assert web.requests == []


@pytest.mark.parametrize(
    "url",
    [
        "https://app.example",
        "https://app.example/",
        "https://app.example:8443/client.json",
        "https://user@app.example/client.json",
        "https://app.example/a/../client.json",
        "https://app.example/client.json#f",
        "https://app.example/" + "a" * 600,
        "http://app.example/client.json",
    ],
)
async def test_unsafe_client_id_urls_are_never_fetched(
    http: httpx2.AsyncClient, web: FakeWeb, url: str
) -> None:
    response = await http.get(
        "/authorize", params=params(url, "https://app.example/callback", pkce()[1])
    )
    assert response.status_code == 400
    assert web.requests == []


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(302, headers={"location": "http://169.254.169.254/latest"}),
        httpx.Response(404),
        httpx.Response(200, text="<html>", headers={"content-type": "text/html"}),
        httpx.Response(200, content=b"not json", headers={"content-type": "application/json"}),
        httpx.Response(200, json=["list"]),
        httpx.Response(200, json={"padding": "x" * 20_000}),
    ],
)
async def test_bad_metadata_responses_are_rejected(
    http: httpx2.AsyncClient, web: FakeWeb, response: httpx.Response
) -> None:
    web.response = response
    result = await http.get(
        "/authorize", params=params(CIMD_URL, "https://app.example/callback", pkce()[1])
    )
    assert result.status_code == 400
    assert "location" not in result.headers
    assert len(web.requests) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"client_id": "https://app.example/other.json"},
        {"client_name": ""},
        {"redirect_uris": []},
        {"redirect_uris": ["http://evil.example/cb"]},
        {"token_endpoint_auth_method": "client_secret_post"},
        {"client_secret": "shared"},
        {"grant_types": ["implicit"]},
        {"response_types": ["token"]},
    ],
)
async def test_invalid_metadata_documents_are_rejected(
    http: httpx2.AsyncClient, web: FakeWeb, change: dict[str, Any]
) -> None:
    web.document = {**web.document, **change}
    result = await http.get(
        "/authorize", params=params(CIMD_URL, "https://app.example/callback", pkce()[1])
    )
    assert result.status_code == 400
    assert "location" not in result.headers


async def test_metadata_fetches_are_rate_limited(
    http: httpx2.AsyncClient, web: FakeWeb, settings: Settings
) -> None:
    statuses = [
        (
            await http.get(
                "/authorize",
                params=params(
                    f"https://app.example/{n}.json", "https://app.example/callback", pkce()[1]
                ),
            )
        ).status_code
        for n in range(settings.oauth_metadata_fetch_max_attempts + 1)
    ]
    assert statuses[-1] == 429
    assert len(web.requests) == settings.oauth_metadata_fetch_max_attempts


async def test_metadata_cache_is_bounded_and_expires(web: FakeWeb) -> None:
    fetcher = ClientMetadataFetcher(
        resolve=web.resolve,
        transport=httpx.MockTransport(web.handle),
        max_entries=1,
        ttl_seconds=0,
    )
    await fetcher.fetch(CIMD_URL)
    await fetcher.fetch(CIMD_URL)
    assert len(web.requests) == 2
    assert not fetcher.cached(CIMD_URL)


async def test_metadata_cache_evicts_the_oldest_entry(web: FakeWeb) -> None:
    urls = [f"https://app.example/{name}.json" for name in ("one", "two", "three")]

    def handle(request: httpx.Request) -> httpx.Response:
        url = f"https://{request.headers['host']}{request.url.path}"
        return httpx.Response(
            200,
            json={
                "client_id": url,
                "client_name": "Metadata app",
                "redirect_uris": ["https://app.example/callback"],
                "token_endpoint_auth_method": "none",
            },
        )

    fetcher = ClientMetadataFetcher(
        resolve=web.resolve,
        transport=httpx.MockTransport(handle),
        max_entries=2,
        ttl_seconds=3600,
    )
    for url in urls:
        assert (await fetcher.fetch(url)).name == "Metadata app"
    assert not fetcher.cached(urls[0])
    assert fetcher.cached(urls[1])
    assert fetcher.cached(urls[2])


async def test_grants_we_do_not_offer_are_dropped_not_fatal(
    http: httpx2.AsyncClient, database: Database, web: FakeWeb
) -> None:
    # Claude's published document also lists the JWT bearer grant.
    grants = ["authorization_code", "refresh_token", "urn:ietf:params:oauth:grant-type:jwt-bearer"]
    web.document["grant_types"] = grants
    _, key = await issue_friend_key(database)
    await connect(http, CIMD_URL, "https://app.example/callback", key)
    created = await register(http, redirect_uris=["https://a.example/cb"], grant_types=grants)
    assert created.json()["grant_types"] == ["authorization_code", "refresh_token"]


async def test_dns64_answers_are_judged_by_the_address_they_embed(
    http: httpx2.AsyncClient, web: FakeWeb
) -> None:
    web.hosts["app.example"] = [PUBLIC_IP, "64:ff9b::5db8:d822"]
    response = await http.get(
        "/authorize", params=params(CIMD_URL, "https://app.example/callback", pkce()[1])
    )
    assert response.status_code == 200


async def test_an_unreachable_address_falls_back_to_the_next_checked_one(web: FakeWeb) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host != PUBLIC_IP:
            raise httpx.ConnectError("no route", request=request)
        return web.handle(request)

    web.hosts["app.example"] = ["2606:2800:220:1::1", PUBLIC_IP]
    fetcher = ClientMetadataFetcher(resolve=web.resolve, transport=httpx.MockTransport(handle))
    assert (await fetcher.fetch(CIMD_URL)).name == "Metadata app"
