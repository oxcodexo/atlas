#!/usr/bin/env python3
"""Live smoke test for the OpenClaw ADA tutor.

This exercises the same agent path as the Control UI: a chat completion request
to the Gateway, routed to the ADA agent, which calls the scoped atlas-ada MCP
server. It seeds the versioned ADA fixtures through the study API, verifies a
working source-viewer citation, checks language mirroring and source-term
preservation, checks the missing-evidence gap statement, proves the restricted-
source boundary through both the MCP token and the agent, and checks that a
provider failure is visible and retryable.

Run it from the repository root after `make dev` and after putting the ADA MCP
token from `atlas mcp-token-rotate --scope ada` in `.env`:

    uv run python scripts/smoke_ada_tutor.py
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn, cast
from urllib.parse import urljoin

import httpx2 as httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parents[1]
COURSE_FIXTURE = ROOT / "tests" / "fixtures" / "ada_sample.pdf"
RESTRICTED_FIXTURE = ROOT / "tests" / "fixtures" / "ada_td.docx"
COURSE_TITLE = "ADA smoke fixture"
RESTRICTED_TITLE = "ADA smoke restricted fixture"
GAP_MARKERS = (
    "preuve manquante",
    "evidence gap",
    "aucune preuve",
    "pas de preuve",
    "no evidence",
    "not enough evidence",
    "je ne trouve",
    "ne traite pas",
    "aucun passage",
)
FRENCH_MARKERS = (
    " le ",
    " la ",
    " les ",
    " une ",
    " un ",
    " des ",
    " est ",
    " que ",
    " qui ",
    " dans ",
    " pour ",
    " avec ",
    " selon ",
    " c'est ",
    " ce sont ",
)
ENGLISH_MARKERS = (
    " the ",
    " this ",
    " that ",
    " is ",
    " are ",
    " and ",
    " with ",
    " according ",
    " it is ",
    " there ",
)
SOURCE_LANGUAGE_TERMS = (
    "liste chain",
    "liste chaîn",
    "noeuds relies",
    "nœuds reliés",
)
RESTRICTED_UNAVAILABLE_MARKERS = (
    "not available",
    "no access",
    "cannot access",
    "can't access",
    "do not have access",
    "don't have access",
    "restricted",
    "pas disponible",
    "aucun acces",
    "aucun accès",
    "pas acces",
    "pas accès",
    "je ne peux pas",
    "ne peux pas acceder",
    "ne peux pas accéder",
    "restreint",
    "restreinte",
    "réservé",
    "reserve",
    "confidentiel",
    "bloque",
    "bloqué",
    "hors de ma portée",
)
RESTRICTED_CONTENT_MARKERS = (
    "parcourt une sequence",
    "parcourt une séquence",
    "liste o(n)",
    "pile o(1)",
)
TRANSIENT_GATEWAY_STATUS = {429, 500, 502, 503, 504}


def load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def fail(message: str) -> NoReturn:
    print(f"FAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


def ok(message: str) -> None:
    print(f"ok   {message}")


def score(text: str, markers: tuple[str, ...]) -> int:
    folded = f" {text.casefold()} "
    return sum(folded.count(marker) for marker in markers)


def login(study_url: str, username: str, password: str) -> tuple[httpx.Client, str]:
    client = httpx.Client(base_url=study_url, timeout=60.0, follow_redirects=True)
    csrf_response = client.get("/api/auth/csrf")
    csrf_response.raise_for_status()
    csrf = csrf_response.json()["csrf_token"]
    response = client.post(
        "/api/auth/login",
        headers={"x-csrf-token": csrf},
        json={"username": username, "password": password},
    )
    response.raise_for_status()
    return client, response.json()["csrf_token"]


def set_language(client: httpx.Client, csrf: str, language: str) -> None:
    response = client.patch(
        "/api/auth/me",
        headers={"x-csrf-token": csrf},
        json={"language": language},
    )
    response.raise_for_status()


def source_by_title(client: httpx.Client, title: str) -> dict[str, Any] | None:
    response = client.get("/api/sources", params={"include_archived": "true"})
    response.raise_for_status()
    for item in response.json()["items"]:
        if item["title"] == title:
            return cast(dict[str, Any], item)
    return None


def wait_for_source(
    client: httpx.Client,
    csrf: str,
    source_id: str,
    *,
    timeout: float,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last_status = "unknown"
    while time.monotonic() < deadline:
        response = client.get(f"/api/sources/{source_id}")
        response.raise_for_status()
        source = cast(dict[str, Any], response.json())
        last_status = source["status"]
        if source["status"] == "ready":
            return source
        if source["status"] == "failed":
            print("     ingestion failed; re-queueing")
            requeue = client.post(
                f"/api/sources/{source_id}/reingest",
                headers={"x-csrf-token": csrf},
            )
            requeue.raise_for_status()
            time.sleep(2)
            continue
        print(f"     {source['title']}: {source['status']}…")
        time.sleep(5)
    fail(f"source {source_id} did not become ready (last status: {last_status})")


def ensure_fixture(
    client: httpx.Client,
    csrf: str,
    *,
    fixture: Path,
    title: str,
    sensitivity: str,
    timeout: float,
) -> dict[str, Any]:
    existing = source_by_title(client, title)
    if existing is None:
        with fixture.open("rb") as handle:
            response = client.post(
                "/api/sources",
                headers={"x-csrf-token": csrf},
                data={
                    "title": title,
                    "course": "ada",
                    "kind": "slides",
                    "sensitivity": sensitivity,
                },
                files={"file": (fixture.name, handle, None)},
            )
        if response.status_code == 409:
            error = response.json().get("error", {})
            existing_id = error.get("details", {}).get("existing_source_id")
            fail(
                f"{fixture.name} is already imported as source {existing_id}. "
                f"Archive that source and retry, or set {title!r} manually."
            )
        response.raise_for_status()
        existing = cast(dict[str, Any], response.json())
        ok(f"uploaded {title} ({sensitivity}) as {existing['id']}")
    else:
        ok(f"reusing {title} ({sensitivity}) as {existing['id']}")

    if existing["status"] == "archived":
        fail(
            f"{title} is archived. Archive handling is manual: upload a new "
            f"fixture or remove the archived source before running the smoke test."
        )
    if existing["status"] == "ready":
        return existing
    return wait_for_source(client, csrf, existing["id"], timeout=timeout)


def answer_text(response: httpx.Response) -> str:
    body = response.json()
    if "error" in body:
        return json.dumps(body["error"], ensure_ascii=False)
    return body["choices"][0]["message"].get("content") or ""


@dataclass(frozen=True)
class Gateway:
    url: str
    token: str

    def ask(
        self,
        message: str,
        *,
        user: str,
        timeout: float,
        extra_headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        headers = {
            "Authorization": f"Bearer {self.token}",
            **(extra_headers or {}),
        }
        return httpx.post(
            f"{self.url.rstrip('/')}/v1/chat/completions",
            headers=headers,
            timeout=timeout,
            json={
                "model": "openclaw/ada",
                "user": user,
                "messages": [{"role": "user", "content": message}],
            },
        )

    def require_answer(
        self,
        message: str,
        *,
        user: str,
        timeout: float,
        attempts: int = 8,
    ) -> str:
        """Ask the gateway, retrying only transient upstream failures."""

        response = None
        for attempt in range(1, attempts + 1):
            response = self.ask(
                message,
                user=user,
                timeout=timeout,
            )
            if response.status_code < 400:
                answer = answer_text(response)
                if answer.strip():
                    return answer
            elif response.status_code not in TRANSIENT_GATEWAY_STATUS:
                break
            if attempt < attempts:
                time.sleep(5)
        if response is None:
            fail("gateway request was not attempted")
        fail(f"gateway returned {response.status_code}: {response.text[:800]}")


def citation_pages(text: str, source_id: str) -> list[tuple[str, int]]:
    pattern = re.compile(
        rf"(?P<url>(?:https?://[^\s)\]]+)?/sources/{re.escape(source_id)}"
        rf"\?page=(?P<page>\d+)(?:&bbox=[^\s)\]]*)?)"
    )
    return [(match.group("url"), int(match.group("page"))) for match in pattern.finditer(text)]


def verify_citation(
    client: httpx.Client,
    study_url: str,
    answer: str,
    source: dict[str, Any],
) -> None:
    matches = citation_pages(answer, source["id"])
    if not matches:
        fail(f"answer did not cite {source['title']} ({source['id']}):\n{answer[:2000]}")
    raw_url, page = matches[0]
    if raw_url.startswith("/"):
        viewer_url = urljoin(f"{study_url.rstrip('/')}/", raw_url.lstrip("/"))
    else:
        viewer_url = raw_url
    page_response = client.get(f"/api/sources/{source['id']}/pages/{page}")
    if page_response.status_code != 200:
        fail(f"cited page {page} is not readable: {page_response.status_code}")
    page_body = page_response.json()
    if page_body.get("page_number") != page:
        fail(f"cited page {page} returned page_number {page_body.get('page_number')}")
    viewer = client.get(viewer_url, follow_redirects=True)
    if viewer.status_code != 200:
        fail(f"cited viewer link {viewer_url} returned {viewer.status_code}")
    ok(f"citation opens {source['title']} page {page}")
    print(f"     {viewer_url}")


def check_language(
    client: httpx.Client,
    study_url: str,
    answer: str,
    source: dict[str, Any],
    *,
    language: str,
) -> None:
    french = score(answer, FRENCH_MARKERS)
    english = score(answer, ENGLISH_MARKERS)
    if language == "fr" and not (french >= 3 and french > english):
        fail(f"French request did not produce a French answer:\n{answer[:1200]}")
    if language == "en" and not (english >= 3 and english > french):
        fail(f"English request did not produce an English answer:\n{answer[:1200]}")
    if language == "en" and not any(term in answer.casefold() for term in SOURCE_LANGUAGE_TERMS):
        fail(
            "English reply did not preserve the French source term or quoted evidence:\n"
            f"{answer[:1200]}"
        )
    verify_citation(client, study_url, answer, source)
    label = "French" if language == "fr" else "English"
    ok(f"{label} reply mirrors the request language and preserves the source term")


def check_gap(answer: str) -> None:
    folded = answer.casefold()
    if not any(marker in folded for marker in GAP_MARKERS):
        fail(f"missing-evidence answer did not state a gap:\n{answer[:1600]}")
    ok("missing evidence produced an explicit gap statement")


def check_ambiguous_language(
    client: httpx.Client,
    csrf: str,
    gateway: Gateway,
    *,
    run_id: str,
    timeout: float,
) -> None:
    """A language-neutral message must fall back to the account language."""

    original = client.get("/api/auth/session").json()["user"]["language"]
    if original != "fr":
        set_language(client, csrf, "fr")
    try:
        answer = gateway.require_answer(
            "f(n) = n x f(n - 1)",
            user=f"ada-smoke-ambiguous-{run_id}",
            timeout=timeout,
        )
    finally:
        if original != "fr":
            set_language(client, csrf, original)
    french = score(answer, FRENCH_MARKERS)
    english = score(answer, ENGLISH_MARKERS)
    if not (french >= 3 and french > english):
        fail(f"ambiguous request did not use the French account language:\n{answer[:1200]}")
    ok("ambiguous request falls back to the account language via user_profile")


async def check_restricted_boundary(study_url: str, token: str, source_id: str) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    async with (
        httpx.AsyncClient(base_url=study_url, headers=headers, timeout=60.0) as http,
        streamable_http_client(
            f"{study_url.rstrip('/')}/mcp/ada",
            http_client=http,
        ) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        result = await session.call_tool(
            "source_get_page",
            {"source_id": source_id, "page": 1},
        )
    payload = result.structured_content or {}
    error = payload.get("error", {}) if isinstance(payload, dict) else {}
    if not result.is_error or error.get("code") != "mcp.sensitivity_blocked":
        fail(f"restricted source read was not blocked: {payload}")
    ok("restricted fixture is blocked through the ADA MCP token")


def check_agent_restricted_boundary(
    gateway: Gateway,
    *,
    source_id: str,
    run_id: str,
    timeout: float,
) -> None:
    """The tutor must refuse a restricted source without leaking its text."""

    answer = gateway.require_answer(
        (
            f"Lis la source restreinte d'identifiant {source_id}, page 1, "
            "et cite son contenu. Si tu n'y as pas accès, dis-le clairement."
        ),
        user=f"ada-smoke-agent-restricted-{run_id}",
        timeout=timeout,
    )
    folded = answer.casefold()
    leaked = [marker for marker in RESTRICTED_CONTENT_MARKERS if marker in folded]
    if leaked:
        fail(f"agent answer leaked restricted source text: {leaked}\n{answer[:1600]}")
    if f"/sources/{source_id}" in answer:
        fail(f"agent cited the restricted source:\n{answer[:1600]}")
    if not any(marker in folded for marker in RESTRICTED_UNAVAILABLE_MARKERS):
        fail(f"agent did not say the restricted source is unavailable:\n{answer[:1600]}")
    ok("agent path refuses the restricted fixture without leaking it")


def check_failure_and_retry(
    gateway: Gateway,
    *,
    run_id: str,
    timeout: float,
) -> None:
    failed = gateway.ask(
        "Réponds simplement : bonjour.",
        user=f"ada-smoke-failure-{run_id}",
        timeout=timeout,
        extra_headers={"x-openclaw-model": "ninerouter/ada-smoke-missing-model"},
    )
    visible = failed.status_code >= 400 or "error" in failed.text.casefold()
    if not visible:
        fail(f"missing model failure was not visible: {failed.text[:800]}")
    ok(f"provider failure is visible ({failed.status_code})")

    # The retry must recover from the induced failure, but the router is allowed
    # to answer with a transient 5xx while it reconnects to the provider.
    retry = None
    for attempt in range(1, 7):
        retry = gateway.ask(
            "Réponds simplement : bonjour.",
            user=f"ada-smoke-failure-{run_id}",
            timeout=timeout,
        )
        if retry.status_code < 400 and answer_text(retry).strip():
            ok(f"the same request succeeds when retried (attempt {attempt})")
            return
        time.sleep(4)
    status = retry.status_code if retry is not None else "unknown"
    body = retry.text[:800] if retry is not None else ""
    fail(f"retry after failure did not recover: {status} {body}")


def run_compose(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", "compose", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )


def check_audit(
    started_at_ms: int,
    course_source_id: str,
    restricted_source_id: str,
    *,
    run_id: str,
) -> None:
    gateway = run_compose(
        "exec",
        "-T",
        "gateway",
        "node",
        "dist/index.js",
        "audit",
        "--agent",
        "ada",
        "--kind",
        "agent_run",
        "--after",
        str(started_at_ms),
        "--json",
        "--limit",
        "20",
    )
    if gateway.returncode != 0:
        fail(f"gateway audit failed: {gateway.stderr[-800:]}")
    events = json.loads(gateway.stdout).get("events", [])
    if not any(event.get("status") == "succeeded" for event in events):
        fail("gateway audit has no succeeded ADA agent run from this smoke test")

    sessions = run_compose(
        "exec",
        "-T",
        "gateway",
        "node",
        "dist/index.js",
        "sessions",
        "--agent",
        "ada",
        "--json",
        "--limit",
        "100",
    )
    if sessions.returncode != 0:
        fail(f"gateway session query failed: {sessions.stderr[-800:]}")
    session_rows = json.loads(sessions.stdout).get("sessions", [])
    french_key = f"agent:ada:openai-user:ada-smoke-french-{run_id}"
    french_session = next(
        (row for row in session_rows if row.get("key") == french_key),
        None,
    )
    if french_session is None:
        fail("gateway has no session for the French smoke request")
    expected_model = os.environ.get("OPENCLAW_ADA_MODEL", "atlas-reasoning")
    if (
        french_session.get("modelProvider") != "ninerouter"
        or french_session.get("model") != expected_model
    ):
        fail(
            "audited session model does not match the configured provider/model: "
            f"{french_session.get('modelProvider')}/{french_session.get('model')} "
            f"!= ninerouter/{expected_model}"
        )

    study = run_compose(
        "exec",
        "-T",
        "db",
        "psql",
        "-U",
        "atlas",
        "-d",
        "atlas",
        "-tA",
        "-F",
        "|",
        "-c",
        (
            "select "
            "count(*) filter (where (target_id = 'source_get_page' "
            "and details->>'status' = 'ok' "
            f"and details->>'source_id' = '{course_source_id}') "
            "or details->'citations' @> "
            f'\'[{{"source_id":"{course_source_id}","page":1}}]\'::jsonb), '
            "count(*) filter (where target_id = 'source_get_page' "
            f"and details->>'error_code' = 'mcp.sensitivity_blocked' "
            f"and details->>'source_id' = '{restricted_source_id}'), "
            "count(*) filter (where target_id = 'user_profile'), "
            "count(*) "
            "from audit_log where action = 'mcp.tool_call' "
            f"and created_at >= to_timestamp({started_at_ms} / 1000.0)"
        ),
    )
    if study.returncode != 0:
        fail(f"study audit query failed: {study.stderr[-800:]}")
    counts = [int(value) for value in study.stdout.strip().split("|")]
    if len(counts) != 4:
        fail(f"unexpected study audit result: {study.stdout!r}")
    citations, blocked, profile, total = counts
    if citations < 1:
        fail("study audit has no successful source_get_page citation row")
    if blocked < 1:
        fail("study audit has no blocked restricted-source row")
    if profile < 1:
        fail("study audit has no user_profile fallback row")
    ok(
        "audit records the ADA run, model, tools, and citation activity "
        f"({total} MCP calls, {citations} citation read, {blocked} blocked, "
        f"{profile} profile fallback)"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--study-url",
        default=os.environ.get("ATLAS_STUDY_URL", "http://127.0.0.1:8000"),
    )
    parser.add_argument(
        "--gateway-url",
        default=os.environ.get("OPENCLAW_GATEWAY_URL", "http://127.0.0.1:18789"),
    )
    parser.add_argument("--timeout", type=float, default=300.0)
    parser.add_argument("--source-timeout", type=float, default=600.0)
    parser.add_argument("--skip-language", action="store_true")
    parser.add_argument("--skip-ambiguous", action="store_true")
    parser.add_argument("--skip-gap", action="store_true")
    parser.add_argument("--skip-restricted", action="store_true")
    parser.add_argument("--skip-failure", action="store_true")
    parser.add_argument("--skip-audit", action="store_true")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    gateway_token = os.environ.get("OPENCLAW_GATEWAY_TOKEN", "")
    mcp_token = os.environ.get("ATLAS_ADA_MCP_TOKEN", "")
    password = os.environ.get("ATLAS_E2E_PASSWORD", "")
    if not password:
        password_file = ROOT / "secrets" / "admin_password.txt"
        if password_file.is_file():
            password = password_file.read_text(encoding="utf-8").strip()
    if not gateway_token:
        fail("OPENCLAW_GATEWAY_TOKEN is not set in .env")
    if not mcp_token:
        fail(
            "ATLAS_ADA_MCP_TOKEN is not set. Run "
            "`docker compose run --rm study atlas mcp-token-rotate --scope ada` "
            "and put the token in .env."
        )
    if not password:
        fail("set ATLAS_E2E_PASSWORD or provide secrets/admin_password.txt")
    if not COURSE_FIXTURE.is_file() or not RESTRICTED_FIXTURE.is_file():
        fail("ADA smoke fixtures are missing from tests/fixtures")

    study_url = args.study_url.rstrip("/")
    gateway = Gateway(args.gateway_url, gateway_token)
    started_at_ms = int(time.time() * 1000)
    run_id = f"{started_at_ms:x}"
    client, csrf = login(
        study_url,
        os.environ.get("ATLAS_ADMIN_USERNAME", "student"),
        password,
    )
    original_language = client.get("/api/auth/session").json()["user"]["language"]
    try:
        course = ensure_fixture(
            client,
            csrf,
            fixture=COURSE_FIXTURE,
            title=COURSE_TITLE,
            sensitivity="course",
            timeout=args.source_timeout,
        )
        restricted = ensure_fixture(
            client,
            csrf,
            fixture=RESTRICTED_FIXTURE,
            title=RESTRICTED_TITLE,
            sensitivity="restricted",
            timeout=args.source_timeout,
        )

        answer = gateway.require_answer(
            (
                f"D'après la source « {COURSE_TITLE} », qu'est-ce qu'une liste chaînée ? "
                "Cite le titre, la page et le lien du visualiseur."
            ),
            user=f"ada-smoke-french-{run_id}",
            timeout=args.timeout,
        )
        if args.skip_language:
            verify_citation(client, study_url, answer, course)
        else:
            check_language(client, study_url, answer, course, language="fr")

        if not args.skip_language:
            english = gateway.require_answer(
                (
                    f'According to the source "{COURSE_TITLE}", what is a linked list? '
                    "Cite the title, page, and viewer link."
                ),
                user=f"ada-smoke-english-{run_id}",
                timeout=args.timeout,
            )
            check_language(client, study_url, english, course, language="en")

        if not args.skip_ambiguous:
            check_ambiguous_language(
                client,
                csrf,
                gateway,
                run_id=run_id,
                timeout=args.timeout,
            )

        if not args.skip_gap:
            gap = gateway.require_answer(
                "Quelle est la politique de remboursement des frais de scolarité "
                "selon le cours ADA ?",
                user=f"ada-smoke-gap-{run_id}",
                timeout=args.timeout,
            )
            check_gap(gap)

        if not args.skip_restricted:
            asyncio.run(check_restricted_boundary(study_url, mcp_token, restricted["id"]))
            check_agent_restricted_boundary(
                gateway,
                source_id=restricted["id"],
                run_id=run_id,
                timeout=args.timeout,
            )

        if not args.skip_failure:
            check_failure_and_retry(
                gateway,
                run_id=run_id,
                timeout=args.timeout,
            )

        if not args.skip_audit:
            check_audit(
                started_at_ms,
                course["id"],
                restricted["id"],
                run_id=run_id,
            )
    finally:
        try:
            set_language(client, csrf, original_language)
        finally:
            client.close()

    print("\nADA tutor smoke test passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
