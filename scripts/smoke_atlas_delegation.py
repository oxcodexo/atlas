#!/usr/bin/env python3
"""Live smoke test for ATLAS delegation and the six course tutors.

This exercises the same path as the Control UI: a chat completion request to the
Gateway routes to ATLAS, ATLAS resolves the course, language, and mode, then
delegates to the matching tutor with ``sessions_spawn``. Each tutor uses only its
own scoped MCP server prefix. The script seeds one small course source per
course, asks one question per course through ATLAS, checks the cited answer and
reply language, and verifies the delegation chain and tool use in both the
gateway audit and the study audit log. Before the chat questions it also
exercises the scoped quiz contract through the MCP tokens for every chat quiz
mode: safe quiz views, durable progress and resume, numeric tolerance, rubric
and judge short-answer grading (including the provisional approval branch when
the judge is low-confidence), code pass/fail/timeout/violation in the study
sandbox, sanitized feedback, one final grading with mastery deltas, attempt
history, the exam-critical approval gate, cross-scope isolation, and a dry-run
practice ``sandbox_run`` that creates no attempt or mastery change. It also
checks the ATLAS progress mastery widget contract, verifies the pinned overview
refreshes after a graded quiz in every mode, exercises a mastery drill-down,
and checks that no standalone progress archive surface was added.

Run it from the repository root after ``make dev`` and after putting every
scoped MCP token from ``atlas mcp-token-rotate --scope <scope>`` in ``.env``:

    uv run python scripts/smoke_atlas_delegation.py
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn, cast
from urllib.parse import quote, urljoin

import httpx2 as httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

ROOT = Path(__file__).resolve().parents[1]
FRENCH_WORDS = frozenset(
    {
        "le",
        "la",
        "les",
        "un",
        "une",
        "des",
        "du",
        "de",
        "et",
        "ou",
        "est",
        "sont",
        "etait",
        "etaient",
        "etre",
        "que",
        "qui",
        "dans",
        "pour",
        "avec",
        "sur",
        "par",
        "ce",
        "cette",
        "ces",
        "cet",
        "il",
        "elle",
        "ils",
        "elles",
        "au",
        "aux",
        "en",
        "selon",
        "se",
        "sa",
        "son",
        "ses",
        "leur",
        "leurs",
        "nous",
        "vous",
        "je",
        "tu",
        "on",
        "ne",
        "pas",
        "plus",
        "mais",
        "si",
        "alors",
        "comme",
        "dont",
        "chaque",
        "tout",
        "tous",
        "toute",
        "toutes",
        "aussi",
        "peut",
        "doivent",
        "doit",
        "ont",
        "avoir",
        "fait",
        "faire",
        "c'est",
    }
)
ENGLISH_WORDS = frozenset(
    {
        "the",
        "a",
        "an",
        "and",
        "or",
        "of",
        "to",
        "in",
        "on",
        "for",
        "with",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "by",
        "this",
        "that",
        "these",
        "those",
        "it",
        "its",
        "as",
        "at",
        "from",
        "according",
        "there",
        "their",
        "they",
        "we",
        "you",
        "not",
        "but",
        "if",
        "then",
        "than",
        "which",
        "who",
        "what",
        "when",
        "where",
        "how",
        "can",
        "will",
        "would",
        "should",
        "could",
        "has",
        "have",
        "had",
        "do",
        "does",
        "did",
        "each",
        "all",
        "any",
        "some",
        "more",
        "most",
        "other",
        "such",
        "only",
        "also",
    }
)
CITATION_LINK = re.compile(r"\[[^\]]*\]\([^)]*\)")
BARE_URL = re.compile(r"https?://\S+|/sources/\S+")
QUOTED_SPAN = re.compile(r'"[^"]*"|“[^”]*”|«[^»]*»')
TRANSIENT_GATEWAY_STATUS = {429, 500, 502, 503, 504}
READ_TOOL_NAMES = {
    "wiki_index",
    "wiki_search",
    "wiki_get",
    "source_search",
    "source_get_page",
    "wiki_lint",
    "user_profile",
}
CODE_EXERCISE_COURSE = "ada"
CODE_EXERCISE_ID = "ada.recursive-sum"
CODE_CONCEPT = "ada.concept.recursion"
RECURSIVE_SUM_PASS = (
    "def recursive_sum(n: int) -> int:\n"
    "    if n == 0:\n"
    "        return 0\n"
    "    return n + recursive_sum(n - 1)\n"
)
RECURSIVE_SUM_FAIL = "def recursive_sum(n: int) -> int:\n    return 0\n"
RECURSIVE_SUM_TIMEOUT = "def recursive_sum(n: int) -> int:\n    while True:\n        pass\n"
RECURSIVE_SUM_VIOLATION = (
    "import socket\ndef recursive_sum(n: int) -> int:\n    socket.socket()\n    return 0\n"
)
SANDBOX_ANSWER_KEYS = {
    "status",
    "feedback",
    "feedback_code",
    "tests_passed",
    "tests_failed",
    "duration_ms",
}
RAW_SANDBOX_MARKERS = (
    "ATLAS_SANDBOX_VIOLATION",
    "test_recursive_sum",
    "Traceback",
    "pytest",
)

COURSE_CASES: tuple[dict[str, Any], ...] = (
    {
        "code": "ada",
        "tutor": "ADA",
        "fr": "Programmation Python & Structures de Données",
        "title": "ADA smoke delegation fixture",
        "fact": "Une liste chaînée stocke des nœuds reliés.",
        "language": "fr",
        "mode": "explain",
        "question": (
            "Dans le cours Programmation Python & Structures de Données, "
            "d'après la source « ADA smoke delegation fixture », qu'est-ce "
            "qu'une liste chaînée ? Explique et cite le titre et la page, puis "
            "copie l'URL de citation exacte renvoyée par l'outil source."
        ),
        "expected": ("liste", "cha", "nœud", "noeud"),
    },
    {
        "code": "euler",
        "tutor": "EULER",
        "fr": "Mathématiques Appliquées à l'IA",
        "title": "EULER smoke delegation fixture",
        "fact": "La dérivée de x^2 est 2x.",
        "language": "en",
        "mode": "solve",
        "question": (
            "In the Applied Mathematics for AI course, according to the source "
            '"EULER smoke delegation fixture", what is the derivative of x^2? '
            "Solve it step by step, then cite the title and page, and copy the "
            "exact citation URL returned by the source tool."
        ),
        "expected": ("2x", "dérivée", "derivee", "x^2"),
    },
    {
        "code": "turing",
        "tutor": "TURING",
        "fr": "Fondements de l'IA et du Machine Learning",
        "title": "TURING smoke delegation fixture",
        "fact": "Un perceptron est un classifieur linéaire.",
        "language": "fr",
        "mode": "explain",
        "question": (
            "Dans le cours Fondements de l'IA et du Machine Learning, d'après "
            "la source « TURING smoke delegation fixture », qu'est-ce qu'un "
            "perceptron ? Explique et cite le titre, la page et le lien du "
            "visualiseur."
        ),
        "expected": ("perceptron", "classifieur", "classifier", "linéaire", "linear"),
    },
    {
        "code": "codd",
        "tutor": "CODD",
        "fr": "Bases de Données SQL & NoSQL",
        "title": "CODD smoke delegation fixture",
        "fact": "Une clé primaire identifie chaque ligne de façon unique.",
        "language": "en",
        "mode": "explain",
        "question": (
            "In the SQL & NoSQL Databases course, according to the source "
            '"CODD smoke delegation fixture", what is a primary key? Explain '
            "and cite the title and page, and copy the exact citation URL "
            "returned by the source tool."
        ),
        "expected": ("clé primaire", "primary key", "unique", "ligne", "row"),
    },
    {
        "code": "shannon",
        "tutor": "SHANNON",
        "fr": "Compétence Numérique & Culture IA",
        "title": "SHANNON smoke delegation fixture",
        "fact": "Le phishing est une attaque d'ingénierie sociale.",
        "language": "fr",
        "mode": "explain",
        "question": (
            "Dans le cours Compétence Numérique & Culture IA, d'après la source "
            "« SHANNON smoke delegation fixture », qu'est-ce que le phishing ? "
            "Explique et cite le titre et la page, puis copie l'URL de citation "
            "exacte renvoyée par l'outil source."
        ),
        "expected": ("phishing", "ingénierie sociale", "social engineering"),
    },
    {
        "code": "berners",
        "tutor": "BERNERS",
        "fr": "Développement Web & API REST Hybride",
        "title": "BERNERS smoke delegation fixture",
        "fact": "Une API REST utilise les méthodes HTTP GET et POST.",
        "language": "en",
        "mode": "explain",
        "question": (
            "In the Web Development & Hybrid REST APIs course, according to the "
            'source "BERNERS smoke delegation fixture", which HTTP methods does '
            "a REST API use? Explain and cite the title and page, and copy the "
            "exact citation URL returned by the source tool."
        ),
        "expected": ("get", "post", "http"),
    },
)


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


def numeric_probe_value(answer_key: dict[str, Any]) -> str | None:
    """Return a numeric probe inside the stored tolerance, if the key is usable."""

    value = answer_key.get("value")
    tolerance = answer_key.get("tolerance", 0)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if isinstance(tolerance, bool) or not isinstance(tolerance, int | float) or tolerance < 0:
        return None
    probe = float(value)
    if tolerance > 0:
        probe += float(tolerance) / 2
    return format(probe, ".12g")


def short_answer_is_provisional(judge: Any) -> bool:
    """Whether a short-answer judge result must wait for human approval."""

    return (
        isinstance(judge, dict)
        and judge.get("high_confidence") is False
        and judge.get("review_status") == "pending"
        and bool(judge.get("review_item_id"))
    )


def code_sandbox_is_sanitized(answer: dict[str, Any]) -> bool:
    """Whether a graded code item exposes only the sanitized sandbox contract."""

    sandbox = answer.get("sandbox")
    if not isinstance(sandbox, dict) or not set(sandbox) <= SANDBOX_ANSWER_KEYS:
        return False
    serialized = json.dumps(answer, ensure_ascii=False)
    return not any(marker in serialized for marker in RAW_SANDBOX_MARKERS)


def concept_state(payload: dict[str, Any], concept_id: str) -> dict[str, Any] | None:
    for item in payload.get("concepts") or []:
        if isinstance(item, dict) and item.get("concept_id") == concept_id:
            return item
    return None


def progress_evidence_snapshot(payload: dict[str, Any]) -> dict[str, tuple[Any, Any]]:
    """Capture evidence markers that change only when mastery is updated."""

    return {
        str(item.get("concept_id")): (item.get("attempt_count"), item.get("last_evidence_at"))
        for item in payload.get("concepts") or []
        if isinstance(item, dict)
    }


PROGRESS_WIDGET_NAME = "study-mastery-overview"
PROGRESS_PROMPT_REQUIRED = (
    "study-mastery-overview",
    'title: "Mastery overview"',
    "pin: true",
    'size: "lg"',
    'presentation: {"frame": "card"}',
    'capabilities: {"tools": ["prompt"]}',
    "show_widget",
    "fixed template",
    "no hardcoded colors",
    "no external resources",
    "sendPrompt",
    "targeted quiz",
    "escape interpolated labels and ids",
    "at most 4,000 characters",
    "never start them with `/`",
    "per-course mastery bars",
    "mean mastery of that course's visible concepts",
    "weak concepts",
    "suggested next",
    "last-updated",
    "no attempts yet",
    "replace the pinned widget in place",
    "without a page reload",
    "markdown fallback",
    "compact markdown fallback with the same overview",
    "per-course mastery bars as text or a table",
    "practice suggestions the student can ask for",
    "last-updated timestamp",
    "never omit the overview",
    "progress_card",
    "Question 3 of 10",
    "never use `progress_card` for academic mastery",
    "update or clear it when the quiz is graded or abandoned",
    "multiple_choice",
    "numeric",
    "short_answer",
    "code",
    "provisional short-answer grade still refreshes",
    "progress_get",
    "mastery_get",
    "confidence, mastery band",
    "prerequisites",
    "supporting attempts",
    "prerequisite_of",
    "mcp.sensitivity_blocked",
    "mcp.not_found",
    "excludes personal and restricted material",
    "never reconstruct or mention hidden content",
    "progress archive",
    "progress page",
    "cron",
    "unsolicited push",
    "never set up a cron job, automation, or unsolicited push",
)
PROGRESS_ARCHIVE_MARKERS = (
    "ProgressArchive",
    "progress/archive",
    "progress-archive",
    "progress_archive",
    "read-only progress",
)


def missing_progress_prompt_contract(text: str) -> list[str]:
    """Return progress widget contract tokens missing from the ATLAS prompt."""

    folded = " ".join(text.casefold().split())
    return [
        token
        for token in PROGRESS_PROMPT_REQUIRED
        if " ".join(token.casefold().split()) not in folded
    ]


def course_mastery_bars(payload: dict[str, Any]) -> dict[str, float]:
    """Compute the per-course mastery bars shown by the progress widget."""

    grouped: dict[str, list[float]] = {}
    for item in payload.get("concepts") or []:
        if not isinstance(item, dict):
            continue
        course = str(item.get("course") or "")
        mastery = item.get("mastery")
        if not course or isinstance(mastery, bool) or not isinstance(mastery, int | float):
            continue
        grouped.setdefault(course, []).append(float(mastery))
    return {
        course: round(sum(values) / len(values), 6) for course, values in sorted(grouped.items())
    }


def practice_prompt(concept: dict[str, Any]) -> str:
    """Build the widget Practice prompt for one visible concept."""

    concept_id = str(concept.get("concept_id") or "").strip()
    label = str(concept.get("label") or concept_id).strip()
    return f"Practice {label} ({concept_id}) with a targeted quiz."


def practice_prompt_is_valid(prompt: str, concept_id: str) -> bool:
    """Apply the show_widget sendPrompt contract to a Practice button prompt."""

    text = prompt.strip()
    folded = text.casefold()
    target = concept_id.strip()
    return (
        bool(text)
        and bool(target)
        and len(text) <= 4000
        and not text.startswith("/")
        and "practice" in folded
        and "targeted quiz" in folded
        and target in text
    )


def progress_widget_problem(
    payload: dict[str, Any],
    *,
    course: str | None = None,
) -> str | None:
    """Validate the mastery overview fields the pinned widget and fallback need."""

    if course is not None and payload.get("course") != course:
        return f"course {payload.get('course')!r} does not match {course!r}"
    if not isinstance(payload.get("bands"), dict):
        return "missing bands"
    concepts = payload.get("concepts")
    if not isinstance(concepts, list):
        return "missing concepts"
    if not isinstance(payload.get("weak_concepts"), list):
        return "missing weak_concepts"
    if not isinstance(payload.get("recent_attempts"), list):
        return "missing recent_attempts"
    if "suggested_next" not in payload:
        return "missing suggested_next"
    if "last_updated_at" not in payload:
        return "missing last_updated_at"
    for item in concepts:
        if not isinstance(item, dict):
            return "concept entry is not an object"
        for key in ("concept_id", "label", "course", "mastery", "band", "confidence"):
            if key not in item:
                return f"concept entry is missing {key}"
    bars = course_mastery_bars(payload)
    if set(bars) != {str(item["course"]) for item in concepts}:
        return f"course mastery bars do not match concepts: {bars}"
    for item in payload["weak_concepts"]:
        if not isinstance(item, dict):
            return "weak concept entry is not an object"
        concept_id = str(item.get("concept_id") or "")
        if not practice_prompt_is_valid(practice_prompt(item), concept_id):
            return f"invalid Practice prompt for weak concept {concept_id!r}"
    suggested = payload.get("suggested_next")
    if suggested is not None:
        if not isinstance(suggested, dict):
            return "suggested_next is not an object"
        concept_id = str(suggested.get("concept_id") or "")
        if not isinstance(suggested.get("reason"), str) or not suggested["reason"]:
            return "suggested_next is missing a reason"
        if not practice_prompt_is_valid(practice_prompt(suggested), concept_id):
            return f"invalid Practice prompt for {concept_id!r}"
    last_updated_at = payload.get("last_updated_at")
    if last_updated_at is not None and not isinstance(last_updated_at, str):
        return "last_updated_at is not a timestamp string or null"
    return None


def mastery_detail_problem(
    payload: dict[str, Any],
    *,
    concept_id: str,
    attempt_id: str | None = None,
) -> str | None:
    """Validate the mastery_get detail behind a chat drill-down."""

    concept = payload.get("concept")
    if not isinstance(concept, dict):
        return "missing concept detail"
    if concept.get("concept_id") != concept_id:
        return f"concept detail id {concept.get('concept_id')!r} does not match {concept_id!r}"
    for key in (
        "label",
        "course",
        "mastery",
        "confidence",
        "band",
        "prerequisites",
        "prerequisite_of",
        "supporting_attempts",
    ):
        if key not in concept:
            return f"concept detail is missing {key}"
    confidence = concept["confidence"]
    if isinstance(confidence, bool) or not isinstance(confidence, int | float):
        return "concept confidence is not numeric"
    if not 0.0 <= float(confidence) <= 1.0:
        return f"concept confidence is out of bounds: {confidence!r}"
    if not isinstance(concept["prerequisites"], list):
        return "concept prerequisites are not a list"
    if not isinstance(concept["prerequisite_of"], list):
        return "concept prerequisite_of is not a list"
    supporting = concept["supporting_attempts"]
    if not isinstance(supporting, list):
        return "supporting_attempts is not a list"
    if attempt_id is not None:
        matches = [
            item
            for item in supporting
            if isinstance(item, dict) and str(item.get("id") or "") == attempt_id
        ]
        if not matches:
            return f"supporting_attempts does not include attempt {attempt_id!r}"
        items = matches[0].get("items")
        if not isinstance(items, list) or not items:
            return f"supporting attempt {attempt_id!r} has no item evidence"
        item = items[0]
        if not isinstance(item, dict):
            return "supporting attempt item is not an object"
        for key in ("item_id", "prompt", "is_correct", "score"):
            if key not in item:
                return f"supporting attempt item is missing {key}"
    return None


def progress_archive_surface_problem(root: Path = ROOT) -> str | None:
    """Check that no standalone progress archive surface was added.

    The legacy study-app `/progress` routes from before the chat-first rollout
    remain until ticket 10; this probe rejects a replacement archive surface.
    """

    frontend = root / "frontend" / "src"
    if not frontend.is_dir():
        return None
    for path in sorted(frontend.rglob("*")):
        if path.suffix not in {".ts", ".tsx"} or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for marker in PROGRESS_ARCHIVE_MARKERS:
            if marker in text:
                return f"{path.relative_to(root)} contains {marker!r}"
    return None


def check_progress_prompt_contract() -> None:
    """Verify the ATLAS prompt carries the progress widget and fallback contract."""

    prompt_path = ROOT / "docker" / "openclaw" / "workspace-atlas" / "AGENTS.md"
    if not prompt_path.is_file():
        fail(f"ATLAS workspace prompt is missing: {prompt_path}")
    missing = missing_progress_prompt_contract(prompt_path.read_text(encoding="utf-8"))
    if missing:
        fail(f"ATLAS prompt is missing the progress mastery widget contract: {missing}")
    archive_problem = progress_archive_surface_problem()
    if archive_problem is not None:
        fail(f"standalone progress archive surface is present: {archive_problem}")
    ok("ATLAS prompt carries the pinned mastery widget, fallback, card, and drill-down contract")


async def fetch_progress_snapshot(
    study_url: str,
    tokens: dict[str, str],
    *,
    course: str | None,
    label: str,
) -> dict[str, Any]:
    """Read and validate the ATLAS mastery overview the widget renders."""

    async with mcp_session(study_url, "atlas", tokens["atlas"]) as atlas:
        arguments = {"course": course} if course is not None else {}
        payload = await mcp_tool(atlas, "progress_get", arguments)
    problem = progress_widget_problem(payload, course=course)
    if problem is not None:
        fail(f"ATLAS mastery overview for {label} is invalid: {problem}: {payload}")
    return payload


def progress_reflects_attempt(
    payload: dict[str, Any],
    attempt: dict[str, Any],
) -> bool:
    """Whether a refreshed overview includes the newly graded attempt."""

    attempt_id = str(attempt.get("id") or "")
    recent = [
        str(item.get("id"))
        for item in payload.get("recent_attempts") or []
        if isinstance(item, dict)
    ]
    last_updated_at = str(payload.get("last_updated_at") or "")
    submitted_at = str(attempt.get("submitted_at") or "")
    return (
        bool(attempt_id)
        and attempt_id in recent
        and bool(last_updated_at)
        and (not submitted_at or last_updated_at == submitted_at)
    )


async def verify_progress_refresh(
    study_url: str,
    tokens: dict[str, str],
    *,
    course: str,
    concept_id: str,
    attempt: dict[str, Any],
    label: str,
    drilldown: bool = False,
) -> None:
    """Verify the pinned overview refreshes after one graded quiz."""

    payload = await fetch_progress_snapshot(
        study_url,
        tokens,
        course=course,
        label=label,
    )
    if not progress_reflects_attempt(payload, attempt):
        fail(f"{course} {label} mastery overview did not refresh after grading: {payload}")
    if drilldown:
        async with mcp_session(study_url, "atlas", tokens["atlas"]) as atlas:
            detail = await mcp_tool(atlas, "mastery_get", {"concept_id": concept_id})
        problem = mastery_detail_problem(
            detail,
            concept_id=concept_id,
            attempt_id=str(attempt.get("id") or ""),
        )
        if problem is not None:
            fail(f"{course} mastery drill-down for {concept_id} is invalid: {problem}: {detail}")
        ok(f"{course} mastery drill-down returned confidence, prerequisites, and attempts")
    ok(f"{course} {label} quiz refreshed the pinned mastery overview")


def language_score(text: str, words: frozenset[str]) -> int:
    """Count language stopwords, ignoring citations and quoted evidence.

    A short answer can quote a source in the other language. The quote is
    evidence, not the reply language, so it must not decide the check.
    """

    cleaned = CITATION_LINK.sub(" ", text)
    cleaned = BARE_URL.sub(" ", cleaned)
    cleaned = QUOTED_SPAN.sub(" ", cleaned)
    tokens = re.findall(r"[^\W\d_]+", cleaned.casefold())
    return sum(token in words for token in tokens)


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


def source_by_title(client: httpx.Client, title: str, course: str) -> dict[str, Any] | None:
    response = client.get("/api/sources", params={"include_archived": "true"})
    response.raise_for_status()
    for item in response.json()["items"]:
        if item["title"] == title and item["course"] == course:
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
            print(f"     {source['title']}: ingestion failed; re-queueing")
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


def build_course_pdf(case: dict[str, Any]) -> bytes:
    """Build a distinct one-page PDF for one smoke course."""

    buffer = io.BytesIO()
    styles = getSampleStyleSheet()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=54,
        rightMargin=54,
        topMargin=54,
        bottomMargin=54,
        title=case["title"],
    )
    story = [
        Paragraph(f"{case['tutor']}: {case['fr']}", styles["Title"]),
        Spacer(1, 18),
        Paragraph(case["fact"], styles["BodyText"]),
        Spacer(1, 18),
        Paragraph(
            "Fait de cours à citer dans le smoke test de délégation ATLAS.",
            styles["BodyText"],
        ),
    ]
    document.build(story)
    return buffer.getvalue()


def ensure_fixture(
    client: httpx.Client,
    csrf: str,
    *,
    case: dict[str, Any],
    timeout: float,
) -> dict[str, Any]:
    title = case["title"]
    existing = source_by_title(client, title, case["code"])
    if existing is None:
        pdf = build_course_pdf(case)
        response = client.post(
            "/api/sources",
            headers={"x-csrf-token": csrf},
            data={
                "title": title,
                "course": case["code"],
                "kind": "slides",
                "sensitivity": "course",
            },
            files={"file": (f"{case['code']}_smoke.pdf", pdf, "application/pdf")},
        )
        if response.status_code == 409:
            error = response.json().get("error", {})
            existing_id = error.get("details", {}).get("existing_source_id")
            fail(
                f"{case['code']} smoke fixture conflicts with source {existing_id}. "
                "Archive that source and retry, or remove it before running."
            )
        response.raise_for_status()
        existing = cast(dict[str, Any], response.json())
        ok(f"uploaded {title} as {existing['id']}")
    else:
        ok(f"reusing {title} as {existing['id']}")

    if existing["status"] == "archived":
        fail(
            f"{title} is archived. Archive handling is manual: upload a new "
            "fixture or remove the archived source before running the smoke test."
        )
    if existing["status"] == "ready":
        return existing
    return wait_for_source(client, csrf, existing["id"], timeout=timeout)


def answer_text(response: httpx.Response) -> str:
    body = response.json()
    if "error" in body:
        return json.dumps(body["error"], ensure_ascii=False)
    return body["choices"][0]["message"].get("content") or ""


def assistant_text(item: dict[str, Any]) -> str:
    content = item.get("content")
    if isinstance(content, str):
        return content.strip()
    pieces: list[str] = []
    for part in content or []:
        if isinstance(part, dict) and part.get("type") == "text":
            text = part.get("text")
            if isinstance(text, str) and text.strip():
                pieces.append(text)
    return "\n\n".join(pieces).strip()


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
        model: str = "openclaw/atlas",
    ) -> httpx.Response:
        return httpx.post(
            f"{self.url.rstrip('/')}/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.token}"},
            timeout=timeout,
            json={
                "model": model,
                "user": user,
                "messages": [{"role": "user", "content": message}],
            },
        )

    def history(self, user: str, *, limit: int = 200) -> list[dict[str, Any]]:
        """Read the gateway session for one OpenAI ``user`` value.

        The OpenAI-compatible endpoint ends its HTTP response when ATLAS yields
        for a subagent. The tutor announcement then starts a follow-up run in
        the same session, so the final answer is read from session history.
        """

        key = quote(f"agent:atlas:openai-user:{user}", safe="")
        response = httpx.get(
            f"{self.url.rstrip('/')}/sessions/{key}/history",
            headers={"Authorization": f"Bearer {self.token}"},
            params={"limit": limit},
            timeout=30,
        )
        if response.status_code == 404:
            return []
        response.raise_for_status()
        return cast(list[dict[str, Any]], response.json().get("items", []))

    def user_message_count(self, user: str) -> int:
        try:
            return sum(1 for item in self.history(user) if item.get("role") == "user")
        except httpx.HTTPError:
            return 0

    def wait_for_answer(
        self,
        user: str,
        *,
        previous_user_messages: int,
        timeout: float,
    ) -> str:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                items = self.history(user)
            except httpx.HTTPError:
                # The gateway can return 503 while a run is settling or the
                # process is restarting. The deadline below is the real limit.
                time.sleep(2)
                continue
            user_indexes = [index for index, item in enumerate(items) if item.get("role") == "user"]
            if len(user_indexes) <= previous_user_messages:
                time.sleep(2)
                continue
            start = user_indexes[-1]
            for item in reversed(items[start + 1 :]):
                if item.get("role") != "assistant":
                    continue
                text = assistant_text(item)
                if text and item.get("stopReason") in {None, "stop"}:
                    return text
            time.sleep(2)
        return ""

    def require_answer(
        self,
        message: str,
        *,
        user: str,
        timeout: float,
        attempts: int = 8,
    ) -> str:
        """Ask ATLAS, retrying only transient upstream failures."""

        response = None
        last_transport_error: Exception | None = None
        for attempt in range(1, attempts + 1):
            # A failed run can leave tool errors and partial history behind.
            # Retry in a fresh session so the next attempt is not compacted and
            # does not resend a growing transcript.
            attempt_user = f"{user}-r{attempt}"
            previous_user_messages = self.user_message_count(attempt_user)
            try:
                response = self.ask(message, user=attempt_user, timeout=timeout)
            except httpx.TransportError as exc:
                response = None
                last_transport_error = exc
            if response is not None:
                if response.status_code < 400:
                    answer = answer_text(response).strip()
                    body = response.json()
                    finish_reason = body.get("choices", [{}])[0].get("finish_reason")
                    if (
                        answer
                        and answer != "No response from OpenClaw."
                        and finish_reason != "tool_calls"
                    ):
                        return answer
                    answer = self.wait_for_answer(
                        attempt_user,
                        previous_user_messages=previous_user_messages,
                        timeout=timeout,
                    )
                    if answer:
                        return answer
                elif response.status_code not in TRANSIENT_GATEWAY_STATUS:
                    break
            if attempt < attempts:
                # Free provider tiers throttle input tokens per minute. Back
                # off long enough for the window to roll over instead of
                # hammering the gateway with the same large prompt.
                time.sleep(min(90, 30 * 2 ** (attempt - 1)))
        if response is None:
            fail(f"gateway did not answer before the request deadline: {last_transport_error!r}")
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


def check_answer(
    client: httpx.Client,
    study_url: str,
    answer: str,
    source: dict[str, Any],
    case: dict[str, Any],
) -> None:
    folded = answer.casefold()
    expected = [term.casefold() for term in case["expected"]]
    if not any(term in folded for term in expected):
        fail(f"{case['tutor']} answer did not contain any of {expected}:\n{answer[:1600]}")
    french = language_score(answer, FRENCH_WORDS)
    english = language_score(answer, ENGLISH_WORDS)
    if case["language"] == "fr" and not (french >= 2 and french > english):
        fail(f"French request to {case['tutor']} did not produce a French answer:\n{answer[:1600]}")
    if case["language"] == "en" and not (english >= 2 and english > french):
        fail(
            f"English request to {case['tutor']} did not produce an English answer:\n"
            f"{answer[:1600]}"
        )
    verify_citation(client, study_url, answer, source)
    label = "French" if case["language"] == "fr" else "English"
    ok(f"ATLAS returned {case['tutor']}'s {label} cited answer")


def run_compose(*args: str, timeout: float = 180.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", "compose", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def gateway_audit(
    agent: str,
    kind: str,
    *,
    after_ms: int,
    limit: int = 500,
) -> list[dict[str, Any]]:
    result = run_compose(
        "exec",
        "-T",
        "gateway",
        "node",
        "dist/index.js",
        "audit",
        "--agent",
        agent,
        "--kind",
        kind,
        "--after",
        str(after_ms),
        "--json",
        "--limit",
        str(limit),
    )
    if result.returncode != 0:
        fail(f"gateway audit for {agent}/{kind} failed: {result.stderr[-800:]}")
    return cast(list[dict[str, Any]], json.loads(result.stdout).get("events", []))


# ``sessions_spawn`` records a child as a ``:subagent:`` session. A spawn that
# asks to be visible is recorded as a ``:dashboard:`` session instead. Both are
# delegated child runs; only the tutor's own channel sessions are not.
DELEGATED_SESSION_MARKERS = (":subagent:", ":dashboard:")


def is_delegated_session_key(value: object) -> bool:
    key = str(value or "")
    return any(marker in key for marker in DELEGATED_SESSION_MARKERS)


def gateway_sessions(agent: str) -> list[dict[str, Any]]:
    result = run_compose(
        "exec",
        "-T",
        "gateway",
        "node",
        "dist/index.js",
        "sessions",
        "--agent",
        agent,
        "--json",
        "--limit",
        "100",
    )
    if result.returncode != 0:
        fail(f"gateway sessions for {agent} failed: {result.stderr[-800:]}")
    return cast(list[dict[str, Any]], json.loads(result.stdout).get("sessions", []))


def export_prompts(agent: str, session_key: str) -> list[str] | None:
    result = run_compose(
        "exec",
        "-T",
        "gateway",
        "node",
        "dist/index.js",
        "sessions",
        "export-trajectory",
        "--agent",
        agent,
        "--session-key",
        session_key,
        "--json",
    )
    if result.returncode != 0:
        return None
    export = json.loads(result.stdout)
    output_dir = str(export["outputDir"])
    prompt_result = run_compose("exec", "-T", "gateway", "cat", f"{output_dir}/prompts.json")
    if prompt_result.returncode != 0:
        return None
    payload = json.loads(prompt_result.stdout)
    # A child may run more than once: the first turn carries the delegation
    # envelope, later turns are continuation prompts. Search every submitted
    # prompt for the envelope instead of assuming the latest turn is the task.
    return [
        str(item.get("prompt") if isinstance(item, dict) else item)
        for item in payload.get("submittedPrompts") or []
    ]


def atlas_spawn_prompt(agent: str, *, after_ms: int) -> str | None:
    """Read the delegation envelope from ATLAS's own spawn call.

    A gateway transcript-writer race can drop a child session even though the
    child answered, so the parent transcript is the fallback source of truth for
    the delegation chain.
    """

    candidates = [
        row
        for row in gateway_sessions("atlas")
        if int(row.get("updatedAt") or 0) >= after_ms - 1_000
    ]
    for row in sorted(candidates, key=lambda item: int(item.get("updatedAt") or 0), reverse=True):
        session_key = str(row.get("key") or "")
        if not session_key:
            continue
        result = run_compose(
            "exec",
            "-T",
            "gateway",
            "node",
            "dist/index.js",
            "sessions",
            "export-trajectory",
            "--agent",
            "atlas",
            "--session-key",
            session_key,
            "--json",
        )
        if result.returncode != 0:
            continue
        output_dir = str(json.loads(result.stdout).get("outputDir") or "")
        if not output_dir:
            continue
        events = run_compose("exec", "-T", "gateway", "cat", f"{output_dir}/events.jsonl")
        if events.returncode != 0:
            continue
        for line in events.stdout.splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            data = event.get("data") or {}
            if data.get("name") != "sessions_spawn":
                continue
            arguments = data.get("arguments") or data.get("args") or {}
            if not isinstance(arguments, dict):
                continue
            task = str(arguments.get("task") or "")
            if arguments.get("agentId") == agent and "atlas delegation" in task.casefold():
                return task
    return None


def child_prompt(agent: str, *, after_ms: int) -> str:
    candidates = [
        row
        for row in gateway_sessions(agent)
        if is_delegated_session_key(row.get("key"))
        and int(row.get("updatedAt") or 0) >= after_ms - 1_000
    ]
    for row in sorted(candidates, key=lambda item: int(item.get("updatedAt") or 0), reverse=True):
        prompts = export_prompts(agent, str(row["key"]))
        if prompts is None:
            continue
        for prompt in prompts:
            if "atlas delegation" in prompt.casefold():
                return prompt
    fallback = atlas_spawn_prompt(agent, after_ms=after_ms)
    if fallback is not None:
        return fallback
    fail(f"no recent delegation envelope found for {agent}")


def check_delegation_prompt(agent: str, case: dict[str, Any], *, after_ms: int) -> None:
    prompt = child_prompt(agent, after_ms=after_ms).casefold()
    if "atlas delegation" not in prompt:
        fail(f"{agent} child prompt has no ATLAS delegation block:\n{prompt[:1200]}")
    for field in ("course:", "question:", "mode:", "language:", "context:"):
        if field not in prompt:
            fail(f"{agent} delegation prompt is missing {field!r}:\n{prompt[:1200]}")
    if case["code"] not in prompt:
        fail(f"{agent} delegation prompt does not name course {case['code']}")
    if f"language: {case['language']}" not in prompt:
        fail(f"{agent} delegation prompt does not carry language {case['language']}")
    if f"mode: {case['mode']}" not in prompt:
        fail(f"{agent} delegation prompt does not carry mode {case['mode']}")
    ok(f"{agent} received a complete ATLAS delegation envelope")


def check_study_audit(started_at_ms: int, *, cases: tuple[dict[str, Any], ...]) -> None:
    result = run_compose(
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
            "select coalesce(details->>'scope', ''), target_id, "
            "coalesce(details->>'status', '') "
            "from audit_log where action = 'mcp.tool_call' "
            f"and created_at >= to_timestamp({started_at_ms} / 1000.0)"
        ),
    )
    if result.returncode != 0:
        fail(f"study audit query failed: {result.stderr[-800:]}")
    rows: dict[str, list[tuple[str, str]]] = {}
    for line in result.stdout.splitlines():
        parts = line.split("|")
        if len(parts) != 3:
            continue
        scope, tool, status = parts
        rows.setdefault(scope, []).append((tool, status))
    for case in cases:
        scoped = rows.get(case["code"], [])
        successful_reads = [
            tool for tool, status in scoped if status == "ok" and tool in READ_TOOL_NAMES
        ]
        if not successful_reads:
            fail(f"study audit has no successful {case['tutor']} MCP read; rows: {scoped}")
        if not any(
            tool in {"wiki_search", "wiki_get", "source_search", "source_get_page"}
            and status == "ok"
            for tool, status in scoped
        ):
            fail(f"study audit shows no evidence search/read for {case['tutor']}; rows: {scoped}")
        ok(f"study audit records {case['tutor']} MCP tools ({len(scoped)} calls)")


def check_gateway_audit(
    started_at_ms: int,
    *,
    cases: tuple[dict[str, Any], ...],
    check_prompts: bool,
) -> None:
    atlas_runs = gateway_audit("atlas", "agent_run", after_ms=started_at_ms)
    if not any(event.get("status") == "succeeded" for event in atlas_runs):
        fail("gateway audit has no succeeded ATLAS run from this smoke test")

    spawns = [
        event
        for event in gateway_audit("atlas", "tool_action", after_ms=started_at_ms)
        if str(event.get("toolName", "")).endswith("sessions_spawn")
        and event.get("status") == "succeeded"
    ]
    if len(spawns) < len(cases):
        fail(
            f"gateway audit shows {len(spawns)} successful sessions_spawn calls; "
            f"expected at least {len(cases)}"
        )
    ok(f"gateway audit records {len(spawns)} ATLAS delegation calls")

    for case in cases:
        runs = gateway_audit(case["code"], "agent_run", after_ms=started_at_ms)
        # The answer check already proves the tutor replied. A gateway
        # transcript-writer race can mark that run failed after its answer was
        # announced, so the chain assertion looks for the delegated run record,
        # not only a succeeded terminal status.
        delegated = [event for event in runs if is_delegated_session_key(event.get("sessionKey"))]
        if not delegated:
            fail(f"gateway audit has no delegated {case['tutor']} run")
        succeeded = sum(event.get("status") == "succeeded" for event in delegated)
        # MCP bundle tool calls are recorded by the study service, not as
        # gateway ``tool_action`` events; the study audit below checks them.
        ok(
            f"gateway audit links ATLAS to {case['tutor']} through "
            f"{len(delegated)} delegated run(s), {succeeded} succeeded"
        )
        if check_prompts:
            check_delegation_prompt(case["code"], case, after_ms=started_at_ms)


@asynccontextmanager
async def mcp_session(
    study_url: str,
    scope: str,
    token: str,
) -> AsyncIterator[ClientSession]:
    async with (
        httpx.AsyncClient(
            base_url=study_url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=120.0,
        ) as http,
        streamable_http_client(
            f"{study_url.rstrip('/')}/mcp/{scope}",
            http_client=http,
        ) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        yield session


async def mcp_tool(
    session: ClientSession,
    name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    result = await session.call_tool(name, arguments)
    if result.is_error:
        fail(f"MCP {name} failed: {result.content[0].text[:1000]}")
    return cast(dict[str, Any], result.structured_content)


async def mcp_error(
    session: ClientSession,
    name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    result = await session.call_tool(name, arguments)
    if not result.is_error:
        fail(f"MCP {name} unexpectedly succeeded: {result.structured_content}")
    payload = json.loads(result.content[0].text)
    return cast(dict[str, Any], payload["error"])


async def generate_code_quiz(
    study_url: str,
    tokens: dict[str, str],
    course: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    async with mcp_session(study_url, course, tokens[course]) as tutor:
        generated = await mcp_tool(
            tutor,
            "quiz_generate",
            {
                "concept_ids": [CODE_CONCEPT],
                "mode": "code",
                "count": 1,
                "difficulty": "easy",
            },
        )
    quiz = generated["quiz"]
    if (
        quiz["mode"] != "code"
        or quiz["ai_generated"] is not False
        or quiz["origin"] != "official"
        or len(quiz["items"]) != 1
    ):
        fail(f"{course} code quiz generation returned an unexpected quiz: {quiz}")
    item = quiz["items"][0]
    if item["mode"] != "code" or item["answer_key"].get("exercise_id") != CODE_EXERCISE_ID:
        fail(f"{course} code quiz selected the wrong exercise: {item}")
    if not item["answer_key"].get("starter_code"):
        fail(f"{course} code quiz omitted public starter_code: {item}")
    return quiz, item


async def save_and_resume_answer(
    study_url: str,
    tokens: dict[str, str],
    *,
    quiz_id: str,
    item_id: str,
    value: str,
    label: str,
) -> dict[str, Any]:
    """Check the ATLAS safe view, save one answer, and resume it in a new session."""

    async with mcp_session(study_url, "atlas", tokens["atlas"]) as atlas:
        safe = await mcp_tool(atlas, "quiz_get", {"quiz_id": quiz_id})
        safe_item = safe["quiz"]["items"][0]
        if safe_item["answer_key"] != {} or safe_item["rationale"] != "":
            fail(f"ATLAS {label} quiz_get exposed answers: {safe_item}")
        saved = await mcp_tool(
            atlas,
            "quiz_progress_save",
            {
                "quiz_id": quiz_id,
                "current_item_id": item_id,
                "answers": [{"item_id": item_id, "value": value}],
            },
        )
        if saved["progress"]["answers"][0]["value"] != value:
            fail(f"ATLAS {label} progress save lost the submitted answer: {saved}")
        history = await mcp_tool(atlas, "quiz_attempts", {"quiz_id": quiz_id})
        if history["items"]:
            fail(f"saving {label} progress graded the quiz: {history}")

    async with mcp_session(study_url, "atlas", tokens["atlas"]) as atlas:
        resumed = await mcp_tool(atlas, "quiz_progress_get", {"quiz_id": quiz_id})
        progress = resumed.get("progress")
        if progress is None or progress["answers"][0]["value"] != value:
            fail(f"ATLAS could not resume the {label} answer: {resumed}")
    return safe_item


async def check_numeric_quiz_loop(
    study_url: str,
    tokens: dict[str, str],
    course: str,
    concept: str,
) -> None:
    """Exercise a prose numeric quiz end to end through scoped MCP tokens."""

    async with mcp_session(study_url, course, tokens[course]) as tutor:
        generated = await mcp_tool(
            tutor,
            "quiz_generate",
            {
                "concept_ids": [concept],
                "mode": "numeric",
                "count": 1,
                "difficulty": "medium",
            },
        )
    quiz = generated["quiz"]
    if quiz["mode"] != "numeric" or len(quiz["items"]) != 1:
        fail(f"{course} numeric quiz generation returned an unexpected quiz: {quiz}")
    item = quiz["items"][0]
    if item["choices"]:
        fail(f"{course} numeric quiz item unexpectedly has choices: {item}")
    answer_key = item["answer_key"]
    probe = numeric_probe_value(answer_key)
    if probe is None:
        fail(f"{course} numeric quiz item has no usable answer/tolerance: {answer_key}")
    quiz_id = quiz["id"]
    item_id = item["id"]
    await save_and_resume_answer(
        study_url,
        tokens,
        quiz_id=quiz_id,
        item_id=item_id,
        value=probe,
        label="numeric",
    )

    async with mcp_session(study_url, course, tokens[course]) as tutor:
        graded = await mcp_tool(
            tutor,
            "quiz_grade",
            {
                "quiz_id": quiz_id,
                "answers": [{"item_id": item_id, "value": probe}],
                "duration_seconds": 9,
            },
        )
    attempt = graded["attempt"]
    answer = attempt["answers"][0]
    if attempt["mode"] != "numeric" or attempt["score"] != 1.0:
        fail(f"{course} numeric grading returned an unexpected attempt: {attempt}")
    if answer["is_correct"] is not True:
        fail(f"{course} numeric tolerance was not applied: {answer}")
    if answer["answer_key"].get("tolerance") != answer_key.get("tolerance"):
        fail(f"{course} numeric grading lost the stored tolerance: {answer}")
    if (
        not answer.get("rationale")
        or not answer.get("citations")
        or not answer.get("mastery_delta")
    ):
        fail(f"{course} numeric grading omitted report fields: {answer}")

    async with mcp_session(study_url, "atlas", tokens["atlas"]) as atlas:
        detail = await mcp_tool(atlas, "quiz_attempts", {"attempt_id": attempt["id"]})
        if detail["attempt"]["mode"] != "numeric":
            fail(f"ATLAS numeric attempt detail was wrong: {detail}")
        cleared = await mcp_tool(atlas, "quiz_progress_get", {"quiz_id": quiz_id})
        if cleared.get("progress") is not None:
            fail(f"graded numeric quiz still has in-progress state: {cleared}")
    await verify_progress_refresh(
        study_url,
        tokens,
        course=course,
        concept_id=concept,
        attempt=attempt,
        label="numeric",
    )
    ok(f"{course} numeric quiz applied the stored tolerance and graded once")


async def check_short_answer_quiz_loop(
    study_url: str,
    tokens: dict[str, str],
    course: str,
    concept: str,
) -> None:
    """Exercise prose short-answer grading and the provisional review branch."""

    async with mcp_session(study_url, course, tokens[course]) as tutor:
        generated = await mcp_tool(
            tutor,
            "quiz_generate",
            {
                "concept_ids": [concept],
                "mode": "short_answer",
                "count": 1,
                "difficulty": "medium",
            },
        )
    quiz = generated["quiz"]
    if quiz["mode"] != "short_answer" or len(quiz["items"]) != 1:
        fail(f"{course} short-answer generation returned an unexpected quiz: {quiz}")
    item = quiz["items"][0]
    answer_key = item["answer_key"]
    reference = str(answer_key.get("reference_answer") or "").strip()
    rubric = answer_key.get("rubric") or []
    if item["choices"] or not reference or not rubric:
        fail(f"{course} short-answer item is missing its rubric or reference: {item}")
    words = reference.split()
    answer_text = " ".join(words[: max(1, (len(words) * 2) // 3)])
    quiz_id = quiz["id"]
    item_id = item["id"]

    async with mcp_session(study_url, "atlas", tokens["atlas"]) as atlas:
        before_progress = await mcp_tool(atlas, "progress_get", {"course": course})
    before_state = concept_state(before_progress, concept)
    await save_and_resume_answer(
        study_url,
        tokens,
        quiz_id=quiz_id,
        item_id=item_id,
        value=answer_text,
        label="short-answer",
    )

    async with mcp_session(study_url, course, tokens[course]) as tutor:
        graded = await mcp_tool(
            tutor,
            "quiz_grade",
            {
                "quiz_id": quiz_id,
                "answers": [{"item_id": item_id, "value": answer_text}],
                "duration_seconds": 15,
            },
        )
    attempt = graded["attempt"]
    answer = attempt["answers"][0]
    judge = answer.get("judge")
    if attempt["mode"] != "short_answer" or not isinstance(judge, dict):
        fail(f"{course} short-answer grading returned an unexpected attempt: {attempt}")
    if not judge.get("feedback") or judge.get("confidence") is None:
        fail(f"{course} short-answer grading omitted judge feedback: {answer}")
    if len(judge.get("criteria") or []) != len(rubric):
        fail(f"{course} short-answer judge did not score every rubric item: {answer}")
    if not answer.get("rationale") or not answer.get("citations"):
        fail(f"{course} short-answer grading omitted rationale or citations: {answer}")

    if short_answer_is_provisional(judge):
        if answer.get("mastery_delta") != []:
            fail(f"provisional short-answer grade changed mastery: {answer}")
        review_item_id = judge["review_item_id"]
        async with mcp_session(study_url, "atlas", tokens["atlas"]) as atlas:
            after_progress = await mcp_tool(atlas, "progress_get", {"course": course})
            after_problem = progress_widget_problem(after_progress, course=course)
            if after_problem is not None:
                fail(f"provisional short-answer overview is invalid: {after_problem}")
            if not progress_reflects_attempt(after_progress, attempt):
                fail(
                    f"provisional short-answer grade did not refresh the overview: {after_progress}"
                )
            after_state = concept_state(after_progress, concept)
            if (after_state or {}).get("last_evidence_at") != (before_state or {}).get(
                "last_evidence_at"
            ):
                fail("provisional short-answer grade updated mastery before approval")
            queue = await mcp_tool(
                atlas,
                "review_status",
                {"kind": "short_answer_grade", "status": "pending"},
            )
            if not any(entry["id"] == review_item_id for entry in queue["items"]):
                fail(f"provisional short-answer review is missing from Approvals: {queue}")
            review = await mcp_tool(
                atlas,
                "review_status",
                {"review_item_id": review_item_id},
            )
            review_item = review["items"][0]
            proposal = review_item.get("proposal") or {}
            if review_item.get("kind") != "short_answer_grade":
                fail(f"provisional short-answer review has the wrong kind: {review_item}")
            for field in (
                "answer",
                "reference_answer",
                "rubric",
                "criteria",
                "citations",
                "feedback",
            ):
                if field not in proposal:
                    fail(f"provisional short-answer proposal omitted {field}: {review_item}")
            decided = await mcp_tool(
                atlas,
                "review_decide",
                {
                    "review_item_id": review_item_id,
                    "decision": "approved",
                    "reason": "Smoke provisional short-answer approval.",
                },
            )
            if decided["review_item"]["status"] != "approved":
                fail(f"provisional short-answer approval failed: {decided}")
            updated = await mcp_tool(atlas, "quiz_attempts", {"attempt_id": attempt["id"]})
            updated_answer = updated["attempt"]["answers"][0]
            updated_judge = updated_answer.get("judge") or {}
            if (
                updated_judge.get("review_status") != "approved"
                or updated_judge.get("mastery_applied") is not True
            ):
                fail(f"approved short-answer grade was not applied: {updated_answer}")
            if not updated_answer.get("mastery_delta"):
                fail(f"approved short-answer grade omitted mastery delta: {updated_answer}")
            approval_progress = await mcp_tool(atlas, "progress_get", {"course": course})
            approval_problem = progress_widget_problem(approval_progress, course=course)
            if approval_problem is not None:
                fail(f"approved short-answer overview is invalid: {approval_problem}")
            if not progress_reflects_attempt(approval_progress, attempt):
                fail(
                    f"approved short-answer grade did not refresh the overview: {approval_progress}"
                )
            approval_state = concept_state(approval_progress, concept)
            if approval_state is None or approval_state.get("last_evidence_at") == (
                before_state or {}
            ).get("last_evidence_at"):
                fail("approved short-answer grade did not update mastery")
        ok(
            f"{course} provisional short-answer grade waited in Approvals and "
            "updated mastery only after approval"
        )
    else:
        if judge.get("review_status") != "not_required" or judge.get("high_confidence") is not True:
            fail(f"{course} short-answer judge returned an inconsistent state: {judge}")
        if not answer.get("mastery_delta"):
            fail(f"{course} high-confidence short-answer grade omitted mastery delta: {answer}")
        ok(f"{course} short-answer rubric and judge grading updated mastery")

    async with mcp_session(study_url, "atlas", tokens["atlas"]) as atlas:
        cleared = await mcp_tool(atlas, "quiz_progress_get", {"quiz_id": quiz_id})
        if cleared.get("progress") is not None:
            fail(f"graded short-answer quiz still has in-progress state: {cleared}")
    await verify_progress_refresh(
        study_url,
        tokens,
        course=course,
        concept_id=concept,
        attempt=attempt,
        label="short_answer",
    )


async def check_practice_sandbox_run(
    study_url: str,
    tokens: dict[str, str],
    course: str,
) -> None:
    """Verify sandbox_run is a sanitized dry run with no attempt or mastery change."""

    async with mcp_session(study_url, "atlas", tokens["atlas"]) as atlas:
        attempts_before = await mcp_tool(
            atlas,
            "quiz_attempts",
            {"course": course, "limit": 100},
        )
        progress_before = await mcp_tool(atlas, "progress_get", {"course": course})
    async with mcp_session(study_url, course, tokens[course]) as tutor:
        result = await mcp_tool(
            tutor,
            "sandbox_run",
            {"exercise_id": CODE_EXERCISE_ID, "code": RECURSIVE_SUM_PASS},
        )
    if result.get("status") != "passed" or result.get("tests_failed") != 0:
        fail(f"{course} sandbox_run practice check did not pass: {result}")
    if not code_sandbox_is_sanitized({"sandbox": result}):
        fail(f"{course} sandbox_run practice check leaked raw output: {result}")
    async with mcp_session(study_url, "atlas", tokens["atlas"]) as atlas:
        attempts_after = await mcp_tool(
            atlas,
            "quiz_attempts",
            {"course": course, "limit": 100},
        )
        progress_after = await mcp_tool(atlas, "progress_get", {"course": course})
    if [entry["id"] for entry in attempts_before["items"]] != [
        entry["id"] for entry in attempts_after["items"]
    ]:
        fail(f"{course} sandbox_run practice check created a quiz attempt")
    if progress_evidence_snapshot(progress_before) != progress_evidence_snapshot(progress_after):
        fail(f"{course} sandbox_run practice check changed mastery")
    ok(f"{course} sandbox_run stayed a sanitized dry run with no attempt or mastery change")


async def grade_code_scenario(
    study_url: str,
    tokens: dict[str, str],
    course: str,
    code: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    quiz, item = await generate_code_quiz(study_url, tokens, course)
    async with mcp_session(study_url, course, tokens[course]) as tutor:
        graded = await mcp_tool(
            tutor,
            "quiz_grade",
            {
                "quiz_id": quiz["id"],
                "answers": [{"item_id": item["id"], "value": code}],
                "duration_seconds": 6,
            },
        )
    attempt = graded["attempt"]
    answer = attempt["answers"][0]
    if attempt["mode"] != "code" or answer["mode"] != "code":
        fail(f"{course} code grading returned an unexpected attempt: {attempt}")
    if not code_sandbox_is_sanitized(answer):
        fail(f"{course} code grading leaked raw sandbox details: {answer}")
    if not answer.get("rationale") or not isinstance(answer.get("citations"), list):
        fail(f"{course} code grading omitted rationale or citations: {answer}")
    if not isinstance(answer.get("mastery_delta"), list):
        fail(f"{course} code grading omitted mastery delta: {answer}")
    return attempt, answer


async def check_code_quiz_loop(
    study_url: str,
    tokens: dict[str, str],
    course: str,
) -> None:
    """Exercise raw-code submission, sanitized grading, and sandbox outcomes."""

    quiz, item = await generate_code_quiz(study_url, tokens, course)
    quiz_id = quiz["id"]
    item_id = item["id"]
    starter_code = item["answer_key"]["starter_code"]
    safe_item = await save_and_resume_answer(
        study_url,
        tokens,
        quiz_id=quiz_id,
        item_id=item_id,
        value=RECURSIVE_SUM_PASS,
        label="code",
    )
    if safe_item["starter_code"] != starter_code or not safe_item["starter_code"]:
        fail(f"ATLAS code quiz_get did not keep public starter_code: {safe_item}")

    async with mcp_session(study_url, course, tokens[course]) as tutor:
        graded = await mcp_tool(
            tutor,
            "quiz_grade",
            {
                "quiz_id": quiz_id,
                "answers": [{"item_id": item_id, "value": RECURSIVE_SUM_PASS}],
                "duration_seconds": 8,
            },
        )
    attempt = graded["attempt"]
    answer = attempt["answers"][0]
    if (
        attempt["mode"] != "code"
        or attempt["score"] != 1.0
        or attempt["correct_count"] != 1
        or answer["is_correct"] is not True
    ):
        fail(f"{course} passing code attempt returned an unexpected attempt: {attempt}")
    if answer["response"] != {"value": RECURSIVE_SUM_PASS}:
        fail(f"{course} code grading did not receive raw code without a fence: {answer}")
    if answer["sandbox"]["status"] != "passed" or answer["sandbox"]["tests_failed"] != 0:
        fail(f"{course} passing code attempt was not accepted by the sandbox: {answer}")
    if not code_sandbox_is_sanitized(answer) or not answer.get("rationale"):
        fail(f"{course} passing code feedback was incomplete or unsanitized: {answer}")
    if not answer.get("mastery_delta"):
        fail(f"{course} passing code attempt omitted mastery deltas: {answer}")

    async with mcp_session(study_url, "atlas", tokens["atlas"]) as atlas:
        detail = await mcp_tool(atlas, "quiz_attempts", {"attempt_id": attempt["id"]})
        detail_answer = detail["attempt"]["answers"][0]
        if detail["attempt"]["mode"] != "code" or not code_sandbox_is_sanitized(detail_answer):
            fail(f"ATLAS code attempt detail was incomplete or unsanitized: {detail}")
        cleared = await mcp_tool(atlas, "quiz_progress_get", {"quiz_id": quiz_id})
        if cleared.get("progress") is not None:
            fail(f"graded code quiz still has in-progress state: {cleared}")
    await verify_progress_refresh(
        study_url,
        tokens,
        course=course,
        concept_id=CODE_CONCEPT,
        attempt=attempt,
        label="code",
    )
    ok(f"{course} code quiz accepted raw code and returned sanitized pass feedback")

    scenarios = (
        ("fail", RECURSIVE_SUM_FAIL, "failed"),
        ("timeout", RECURSIVE_SUM_TIMEOUT, "timeout"),
        ("violation", RECURSIVE_SUM_VIOLATION, "violation"),
    )
    for label, code, expected_status in scenarios:
        outcome_attempt, outcome_answer = await grade_code_scenario(
            study_url,
            tokens,
            course,
            code,
        )
        if (
            outcome_attempt["score"] != 0.0
            or outcome_attempt["correct_count"] != 0
            or outcome_answer["is_correct"] is not False
        ):
            fail(f"{course} code {label} scenario returned an unexpected result: {outcome_attempt}")
        if outcome_answer["sandbox"]["status"] != expected_status:
            fail(
                f"{course} code {label} scenario expected {expected_status}: "
                f"{outcome_answer['sandbox']}"
            )
        await verify_progress_refresh(
            study_url,
            tokens,
            course=course,
            concept_id=CODE_CONCEPT,
            attempt=outcome_attempt,
            label=f"code-{label}",
        )
        ok(f"{course} code quiz recorded sanitized {label} feedback")


async def check_quiz_loop_async(
    study_url: str,
    tokens: dict[str, str],
    cases: tuple[dict[str, Any], ...],
) -> None:
    """Exercise the server-side chat quiz contract through scoped MCP tokens.

    This covers the student-safe view, durable progress/resume without regrading,
    numeric tolerance, short-answer rubric/judge grading with the provisional
    approval branch, code pass/fail/timeout/violation with sanitized feedback,
    dry-run practice sandbox runs, one final tutor grading with mastery deltas,
    attempt history, the exam-critical review gate, and cross-scope isolation.
    The gateway prompt contract separately covers ATLAS asking one question at a
    time and stripping a fenced code block before saving or grading. Raw code is
    passed directly to the tutor and study sandbox, and hidden tests never cross
    the agent boundary.
    """

    primary = cases[0]["code"]
    secondary = cases[1]["code"] if len(cases) > 1 else primary
    concept = f"{primary}.concept.smoke"
    await fetch_progress_snapshot(study_url, tokens, course=None, label="all courses")

    async with mcp_session(study_url, primary, tokens[primary]) as tutor:
        generated = await mcp_tool(
            tutor,
            "quiz_generate",
            {
                "concept_ids": [concept],
                "mode": "multiple_choice",
                "count": 1,
                "difficulty": "medium",
            },
        )
        quiz = generated["quiz"]
        if quiz["status"] != "approved" or len(quiz["items"]) != 1:
            fail(f"{primary} quiz generation did not produce one approved item: {quiz}")
        quiz_id = quiz["id"]
        item = quiz["items"][0]
        item_id = item["id"]
        correct = item["answer_key"]["choice_id"]
        if not item["choices"] or not item.get("rationale"):
            fail(f"{primary} generated quiz item is incomplete: {item}")
        tutor_save = await mcp_error(
            tutor,
            "quiz_progress_save",
            {"quiz_id": quiz_id, "current_item_id": item_id, "answers": []},
        )
        if tutor_save["code"] != "mcp.forbidden_scope":
            fail(f"tutor quiz_progress_save was not blocked: {tutor_save}")
        ok(f"{primary} tutor generated and persisted quiz {quiz_id}")

    async with mcp_session(study_url, "atlas", tokens["atlas"]) as atlas:
        safe = await mcp_tool(atlas, "quiz_get", {"quiz_id": quiz_id})
        safe_item = safe["quiz"]["items"][0]
        if safe_item["answer_key"] != {} or safe_item["rationale"] != "":
            fail(f"ATLAS quiz_get exposed answers: {safe_item}")
        if "starter_code" not in safe_item:
            fail(f"ATLAS quiz_get omitted public starter_code: {safe_item}")
        if not safe_item["choices"]:
            fail(f"ATLAS quiz_get did not return the student-safe view: {safe_item}")
        history = await mcp_tool(atlas, "quiz_attempts", {"quiz_id": quiz_id})
        if history["items"]:
            fail(f"ATLAS found an attempt before grading: {history}")

        saved = await mcp_tool(
            atlas,
            "quiz_progress_save",
            {"quiz_id": quiz_id, "current_item_id": item_id, "answers": []},
        )
        if saved["progress"]["current_item_id"] != item_id:
            fail(f"ATLAS progress save did not keep current_item_id: {saved}")
        if saved["quiz"]["items"][0]["answer_key"] != {}:
            fail(f"ATLAS progress save exposed an answer key: {saved['quiz']}")
        if saved["quiz"]["items"][0]["rationale"] != "":
            fail(f"ATLAS progress save exposed a rationale: {saved['quiz']}")

    # A new session must resume the same persisted quiz without regrading.
    async with mcp_session(study_url, "atlas", tokens["atlas"]) as atlas:
        resumed = await mcp_tool(
            atlas,
            "quiz_progress_get",
            {"quiz_id": quiz_id},
        )
        progress = resumed.get("progress")
        if progress is None or progress["current_item_id"] != item_id:
            fail(f"ATLAS could not resume quiz progress in a new session: {resumed}")
        if progress["answers"]:
            fail(f"resumed quiz already has an unexpected answer: {progress}")
        saved = await mcp_tool(
            atlas,
            "quiz_progress_save",
            {
                "quiz_id": quiz_id,
                "current_item_id": item_id,
                "answers": [{"item_id": item_id, "choice_id": correct}],
            },
        )
        if saved["progress"]["answers"][0]["choice_id"] != correct:
            fail(f"ATLAS progress save lost the submitted answer: {saved}")
        listed = await mcp_tool(atlas, "quiz_progress_get", {})
        if not any(entry["quiz"]["id"] == quiz_id for entry in listed["in_progress"]):
            fail(f"ATLAS in-progress listing did not include quiz {quiz_id}: {listed}")
        ungraded = await mcp_tool(atlas, "quiz_attempts", {"quiz_id": quiz_id})
        if ungraded["items"]:
            fail(f"saving progress graded the quiz: {ungraded}")

    async with mcp_session(study_url, primary, tokens[primary]) as tutor:
        graded = await mcp_tool(
            tutor,
            "quiz_grade",
            {
                "quiz_id": quiz_id,
                "answers": [{"item_id": item_id, "choice_id": correct}],
                "duration_seconds": 12,
            },
        )
        attempt = graded["attempt"]
        if (
            attempt["score"] != 1.0
            or attempt["correct_count"] != 1
            or attempt["item_count"] != 1
            or attempt["duration_seconds"] != 12
        ):
            fail(f"{primary} final grading returned an unexpected attempt: {attempt}")
        answer = attempt["answers"][0]
        if not answer.get("rationale") or not answer.get("citations"):
            fail(f"{primary} final grading omitted rationale or citations: {answer}")
        if not answer.get("mastery_delta"):
            fail(f"{primary} final grading omitted mastery deltas: {answer}")
        ok(f"{primary} tutor graded quiz {quiz_id} once with mastery deltas")

    async with mcp_session(study_url, "atlas", tokens["atlas"]) as atlas:
        detail = await mcp_tool(
            atlas,
            "quiz_attempts",
            {"attempt_id": attempt["id"]},
        )
        if detail["attempt"]["id"] != attempt["id"]:
            fail(f"ATLAS attempt detail did not return the graded attempt: {detail}")
        history = await mcp_tool(atlas, "quiz_attempts", {"course": primary})
        if not any(entry["id"] == attempt["id"] for entry in history["items"]):
            fail(f"ATLAS attempt history omitted attempt {attempt['id']}: {history}")
        cleared = await mcp_tool(
            atlas,
            "quiz_progress_get",
            {"quiz_id": quiz_id},
        )
        if cleared.get("progress") is not None:
            fail(f"graded quiz still has in-progress state: {cleared}")
        ok("ATLAS reads attempt detail, history, and cleared progress")
    await verify_progress_refresh(
        study_url,
        tokens,
        course=primary,
        concept_id=concept,
        attempt=attempt,
        label="multiple_choice",
        drilldown=True,
    )

    exam_concept = f"{secondary}.concept.smoke"
    async with mcp_session(study_url, secondary, tokens[secondary]) as tutor:
        gated = await mcp_tool(
            tutor,
            "quiz_generate",
            {
                "concept_ids": [exam_concept],
                "mode": "multiple_choice",
                "count": 1,
                "difficulty": "medium",
                "exam_critical": True,
            },
        )
        gated_quiz = gated["quiz"]
        if gated_quiz["status"] != "pending_review":
            fail(f"exam-critical quiz was not held for review: {gated_quiz}")
        review_items = gated["review_items"]
        if not review_items:
            fail(f"exam-critical quiz created no review items: {gated}")
        gated_id = gated_quiz["id"]
        gated_item_id = gated_quiz["items"][0]["id"]

    async with mcp_session(study_url, "atlas", tokens["atlas"]) as atlas:
        pending = await mcp_tool(atlas, "quiz_get", {"quiz_id": gated_id})
        if pending["quiz"]["status"] != "pending_review":
            fail(f"ATLAS quiz_get hid the pending review state: {pending}")
        if pending["quiz"]["items"]:
            fail(f"ATLAS quiz_get exposed pending exam-critical items: {pending}")
        pending_review = await mcp_tool(
            atlas,
            "review_status",
            {"review_item_id": review_items[0]["id"]},
        )
        pending_item = pending_review["items"][0]
        pending_proposal = pending_item["proposal"]
        if pending_proposal["answer_key"] != {} or pending_proposal["rationale"] != "":
            fail(f"ATLAS review_status exposed a pending exam-critical key: {pending_review}")
        if (
            pending_item["proposed"]["answer_key"] != {}
            or pending_item["proposed"]["rationale"] != ""
        ):
            fail(
                "ATLAS review_status exposed a pending exam-critical proposed key: "
                f"{pending_review}"
            )
        blocked_get = await mcp_error(
            atlas,
            "quiz_progress_get",
            {"quiz_id": gated_id},
        )
        if blocked_get["code"] != "mcp.conflict":
            fail(f"pending exam-critical progress read was not blocked: {blocked_get}")
        blocked_save = await mcp_error(
            atlas,
            "quiz_progress_save",
            {"quiz_id": gated_id, "current_item_id": gated_item_id, "answers": []},
        )
        if blocked_save["code"] != "mcp.conflict":
            fail(f"pending exam-critical progress save was not blocked: {blocked_save}")
        ok(f"{secondary} exam-critical quiz is gated until review approval")

        for review_item in review_items:
            decided = await mcp_tool(
                atlas,
                "review_decide",
                {
                    "review_item_id": review_item["id"],
                    "decision": "approved",
                    "reason": "Quiz smoke approval.",
                },
            )
            if decided["review_item"]["status"] != "approved":
                fail(f"exam-critical quiz item was not approved: {decided}")
        approved = await mcp_tool(atlas, "quiz_get", {"quiz_id": gated_id})
        if approved["quiz"]["status"] != "approved":
            fail(f"exam-critical quiz did not unlock after approval: {approved}")
        if approved["quiz"]["items"][0]["answer_key"] != {}:
            fail(f"approved ATLAS view exposed an answer key: {approved}")
        unlocked = await mcp_tool(
            atlas,
            "quiz_progress_save",
            {"quiz_id": gated_id, "current_item_id": gated_item_id, "answers": []},
        )
        if unlocked["progress"]["quiz_id"] != gated_id:
            fail(f"approved exam-critical progress save failed: {unlocked}")
        ok("exam-critical quiz unlocks after every item is approved")

    if len(cases) > 1:
        async with mcp_session(study_url, secondary, tokens[secondary]) as tutor:
            foreign_attempt = await mcp_error(
                tutor,
                "quiz_attempts",
                {"attempt_id": attempt["id"]},
            )
            if foreign_attempt["code"] != "mcp.forbidden_scope":
                fail(f"foreign attempt read was not blocked: {foreign_attempt}")
            foreign_quiz = await mcp_error(
                tutor,
                "quiz_get",
                {"quiz_id": quiz_id},
            )
            if foreign_quiz["code"] != "mcp.forbidden_scope":
                fail(f"foreign quiz read was not blocked: {foreign_quiz}")
            foreign_progress = await mcp_error(
                tutor,
                "quiz_progress_get",
                {"quiz_id": quiz_id},
            )
            if foreign_progress["code"] != "mcp.forbidden_scope":
                fail(f"foreign progress read was not blocked: {foreign_progress}")
        async with mcp_session(study_url, primary, tokens[primary]) as tutor:
            foreign_progress_save = await mcp_error(
                tutor,
                "quiz_progress_save",
                {
                    "quiz_id": gated_id,
                    "current_item_id": gated_item_id,
                    "answers": [],
                },
            )
            if foreign_progress_save["code"] != "mcp.forbidden_scope":
                fail(f"foreign progress save was not blocked: {foreign_progress_save}")
        ok("quiz attempts and progress stay isolated by token scope")

    await check_numeric_quiz_loop(study_url, tokens, primary, concept)
    await check_short_answer_quiz_loop(study_url, tokens, primary, concept)
    if CODE_EXERCISE_COURSE in tokens:
        await check_practice_sandbox_run(study_url, tokens, CODE_EXERCISE_COURSE)
        await check_code_quiz_loop(study_url, tokens, CODE_EXERCISE_COURSE)
    else:
        print(
            f"skip code quiz smoke: select --course {CODE_EXERCISE_COURSE} "
            "to cover registered code exercises"
        )


def check_quiz_loop(
    study_url: str,
    tokens: dict[str, str],
    cases: tuple[dict[str, Any], ...],
) -> None:
    asyncio.run(check_quiz_loop_async(study_url, tokens, cases))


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
    parser.add_argument("--timeout", type=float, default=600.0)
    parser.add_argument("--source-timeout", type=float, default=600.0)
    parser.add_argument(
        "--pause",
        type=float,
        default=float(os.environ.get("ATLAS_SMOKE_PAUSE_SECONDS", "30")),
        help=(
            "Seconds to wait between course questions (default: 30; set "
            "ATLAS_SMOKE_PAUSE_SECONDS to override). Increase this on a "
            "rate-limited free provider tier."
        ),
    )
    parser.add_argument(
        "--course",
        action="append",
        choices=[case["code"] for case in COURSE_CASES],
        help="Run only this course (repeatable); useful when debugging one tutor.",
    )
    parser.add_argument("--skip-audit", action="store_true")
    parser.add_argument("--skip-prompts", action="store_true")
    parser.add_argument(
        "--skip-quiz",
        action="store_true",
        help=(
            "Skip the scoped MCP quiz-loop smoke (safe view, resume, numeric, "
            "short-answer, code outcomes, dry-run sandbox, grading, gate)."
        ),
    )
    args = parser.parse_args()
    cases = tuple(case for case in COURSE_CASES if not args.course or case["code"] in args.course)

    load_dotenv(ROOT / ".env")
    gateway_token = os.environ.get("OPENCLAW_GATEWAY_TOKEN", "")
    password = os.environ.get("ATLAS_E2E_PASSWORD", "")
    if not password:
        password_file = ROOT / "secrets" / "admin_password.txt"
        if password_file.is_file():
            password = password_file.read_text(encoding="utf-8").strip()
    if not gateway_token:
        fail("OPENCLAW_GATEWAY_TOKEN is not set in .env")
    if not password:
        fail("set ATLAS_E2E_PASSWORD or provide secrets/admin_password.txt")
    missing_tokens = [
        scope
        for scope in ("atlas", *(case["code"] for case in cases))
        if not os.environ.get(f"ATLAS_{scope.upper()}_MCP_TOKEN", "")
    ]
    if missing_tokens:
        fail(
            "missing scoped MCP tokens for: "
            + ", ".join(missing_tokens)
            + ". Run `docker compose run --rm study atlas mcp-token-rotate "
            "--scope <scope>` for each and put the value in .env."
        )

    study_url = args.study_url.rstrip("/")
    tokens = {
        scope: os.environ[f"ATLAS_{scope.upper()}_MCP_TOKEN"]
        for scope in ("atlas", *(case["code"] for case in cases))
    }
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
        check_progress_prompt_contract()
        sources: dict[str, dict[str, Any]] = {}
        for case in cases:
            sources[case["code"]] = ensure_fixture(
                client,
                csrf,
                case=case,
                timeout=args.source_timeout,
            )

        if not args.skip_quiz:
            check_quiz_loop(study_url, tokens, cases)

        for index, case in enumerate(cases):
            if index and args.pause > 0:
                time.sleep(args.pause)
            answer = gateway.require_answer(
                case["question"],
                user=f"atlas-smoke-{case['code']}-{run_id}",
                timeout=args.timeout,
            )
            check_answer(client, study_url, answer, sources[case["code"]], case)

        if not args.skip_audit:
            check_gateway_audit(
                started_at_ms,
                cases=cases,
                check_prompts=not args.skip_prompts,
            )
            check_study_audit(started_at_ms, cases=cases)
        elif not args.skip_prompts:
            for case in cases:
                check_delegation_prompt(case["code"], case, after_ms=started_at_ms)
    finally:
        try:
            set_language(client, csrf, original_language)
        finally:
            client.close()

    print("\nATLAS delegation smoke test passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
