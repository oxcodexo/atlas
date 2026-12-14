#!/usr/bin/env python3
"""Manual per-course golden-set evaluation.

This is an on-demand quality check, not a pass/fail CI test: the provider is
non-deterministic, so the runner saves every answer and reports accuracy,
citation validity, tool use, failures, and latency for a human to judge. Compare
saved runs after a model or prompt change instead of guessing whether it helped.

Typical use from the repository root with the dev stack running:

    uv run python scripts/evaluate_golden_set.py check --course ada
    uv run python scripts/evaluate_golden_set.py run --course euler
    uv run python scripts/evaluate_golden_set.py compare \
        evals/ada/runs/<older>.json evals/ada/runs/<newer>.json

Reference answers and labels live in ``evals/<course>/golden-set.yaml``. Edit
that file, bump its ``version`` and ``updated_at``, then run ``check`` before the
next evaluation. See ``docs/operations.md`` for the full procedure.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import httpx2 as httpx

from atlas.golden_run import (
    RUN_SCHEMA,
    AuditEvent,
    QuestionResult,
    RunRecord,
    assign_tools,
    parse_audit_events,
    render_comparison,
    render_markdown,
)
from atlas.golden_set import (
    DIFFICULTIES,
    GoldenCitation,
    GoldenQuestion,
    GoldenSet,
    ReferenceCheck,
    SourceCatalog,
    SourceRecord,
    check_answer_citations,
    extract_citations,
    load_golden_set,
    score_answer,
    validate_references,
)
from atlas.scopes import COURSE_CODES, Course

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_COURSE: Course = "ada"
PROMPT_FILES = ("AGENTS.md", "SOUL.md", "IDENTITY.md")
GATEWAY_CONFIG = ROOT / "docker" / "openclaw.json"
HARNESS_VERSION = 1
TRANSIENT_STATUS = {429, 500, 502, 503, 504}


def golden_set_path(course: Course) -> Path:
    return ROOT / "evals" / course / "golden-set.yaml"


def runs_dir_for(course: Course) -> Path:
    return ROOT / "evals" / course / "runs"


def tutor_workspace(course: Course) -> Path:
    return ROOT / "docker" / "openclaw" / f"workspace-{course}"


def gateway_agent_model(course: Course) -> str:
    return f"openclaw/{course}"


def load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def fail(message: str) -> None:
    print(f"FAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


def ok(message: str) -> None:
    print(f"ok   {message}")


def isoformat_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def new_run_id() -> str:
    moment = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    return f"{moment}-{time.time_ns() % 0xFFFFFF:06x}"


def sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prompt_metadata(course: Course) -> dict[str, Any]:
    """Hash every file OpenClaw loads as the tutor prompt, in load order."""

    workspace = tutor_workspace(course)
    digest = hashlib.sha256()
    files: list[dict[str, Any]] = []
    for name in PROMPT_FILES:
        path = workspace / name
        data = path.read_bytes()
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(data)
        digest.update(b"\0")
        files.append(
            {
                "name": name,
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )
    return {
        "agent": course,
        "path": relative_to_root(workspace),
        "sha256": digest.hexdigest(),
        "files": files,
    }


def relative_to_root(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def run_process(*args: str, timeout: float = 120.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", "compose", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def git_metadata() -> dict[str, Any]:
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return {
        "git_commit": commit.stdout.strip() if commit.returncode == 0 else None,
        "git_dirty": bool(status.stdout.strip()) if status.returncode == 0 else None,
    }


def read_password() -> str:
    password = os.environ.get("ATLAS_E2E_PASSWORD", "")
    if password:
        return password
    password_file = ROOT / "secrets" / "admin_password.txt"
    if password_file.is_file():
        return password_file.read_text(encoding="utf-8").strip()
    return ""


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


def fetch_catalog(client: httpx.Client) -> SourceCatalog:
    response = client.get("/api/sources", params={"include_archived": "true"})
    response.raise_for_status()
    records: list[SourceRecord] = []
    for item in response.json()["items"]:
        records.append(
            SourceRecord(
                id=str(item["id"]),
                title=str(item["title"]),
                sensitivity=str(item["sensitivity"]),
                page_count=int(item.get("page_count") or 0),
                status=str(item["status"]),
                version=int(item.get("version") or 1),
            )
        )
    return SourceCatalog(records)


def resolve_citation_source(
    catalog: SourceCatalog,
    citation: GoldenCitation,
) -> SourceRecord | None:
    matches = catalog.by_title_matches(citation.source_title)
    return matches[0] if len(matches) == 1 else None


def fetch_page_text(
    client: httpx.Client,
    source: SourceRecord,
    page: int,
) -> str | None:
    response = client.get(f"/api/sources/{source.id}/pages/{page}")
    if response.status_code != 200:
        return None
    body = response.json()
    return str(body.get("text") or body.get("markdown") or "")


def fetch_reference_texts(
    client: httpx.Client,
    golden: GoldenSet,
    catalog: SourceCatalog,
) -> dict[tuple[str, int], str | None]:
    texts: dict[tuple[str, int], str | None] = {}
    for question in golden.questions:
        for citation in question.citations:
            source = resolve_citation_source(catalog, citation)
            if source is None:
                continue
            key = (source.id, citation.page)
            if key not in texts:
                texts[key] = fetch_page_text(client, source, citation.page)
    return texts


def check_references(
    client: httpx.Client,
    golden: GoldenSet,
    catalog: SourceCatalog,
) -> list[ReferenceCheck]:
    texts = fetch_reference_texts(client, golden, catalog)
    checks = validate_references(golden, catalog, texts)
    for check in checks:
        label = f"{check.question_id} {check.source_title} p. {check.page}"
        if check.status == "ok":
            ok(label)
        else:
            detail = f" ({check.detail})" if check.detail else ""
            print(f"FAIL {label}: {check.status}{detail}", file=sys.stderr)
    return checks


def ask_gateway(
    client: httpx.Client,
    *,
    gateway_url: str,
    token: str,
    gateway_model: str,
    user: str,
    message: str,
    timeout: float,
    retries: int,
    retry_delay: float,
) -> tuple[str, str | None, int]:
    attempts = max(1, retries + 1)
    last_status: int | None = None
    last_body = ""
    for attempt in range(1, attempts + 1):
        try:
            response = client.post(
                f"{gateway_url.rstrip('/')}/v1/chat/completions",
                headers={"Authorization": f"Bearer {token}"},
                timeout=timeout,
                json={
                    "model": gateway_model,
                    "user": user,
                    "messages": [{"role": "user", "content": message}],
                },
            )
        except httpx.HTTPError as exc:
            if attempt < attempts:
                time.sleep(retry_delay)
                continue
            return "", f"gateway request failed: {exc}", attempt

        last_status = response.status_code
        last_body = response.text
        if response.status_code < 400:
            try:
                body = response.json()
            except json.JSONDecodeError as exc:
                return "", f"gateway returned invalid JSON: {exc}", attempt
            if not isinstance(body, dict):
                return "", "gateway response is not a JSON object", attempt
            if "error" in body:
                return (
                    "",
                    f"gateway error: {json.dumps(body['error'], ensure_ascii=False)}",
                    attempt,
                )
            try:
                content = body["choices"][0]["message"].get("content") or ""
            except (KeyError, IndexError, TypeError):
                return "", "gateway response has no choices[0].message.content", attempt
            if str(content).strip():
                return str(content), None, attempt
            if attempt < attempts:
                time.sleep(retry_delay)
                continue
            return "", "gateway returned an empty answer", attempt
        if response.status_code not in TRANSIENT_STATUS:
            break
        if attempt < attempts:
            time.sleep(retry_delay)
    return "", f"gateway returned {last_status}: {last_body[:800]}", attempts


def read_audit_events(course: Course, start_epoch: float, end_epoch: float) -> list[AuditEvent]:
    sql = (
        "select coalesce(json_agg(row_to_json(t)), '[]'::json)::text from ("
        "select extract(epoch from created_at) as created_at, actor, "
        "target_id as tool, coalesce(details->>'status', '') as status, "
        "details->>'error_code' as error_code, details->>'source_id' as source_id, "
        "case when details->>'page' ~ '^[0-9]+$' "
        "then (details->>'page')::int end as page "
        f"from audit_log where action = 'mcp.tool_call' and actor = '{course}' "
        f"and created_at >= to_timestamp({start_epoch:.3f}) "
        f"and created_at <= to_timestamp({end_epoch:.3f}) "
        "order by created_at) t"
    )
    result = run_process(
        "exec",
        "-T",
        "db",
        "psql",
        "-U",
        "atlas",
        "-d",
        "atlas",
        "-tA",
        "-c",
        sql,
    )
    if result.returncode != 0:
        raise RuntimeError(f"study audit query failed: {result.stderr[-800:]}")
    return parse_audit_events(result.stdout.strip() or "[]")


def read_observed_models(course: Course, run_id: str) -> dict[str, Any]:
    result = run_process(
        "exec",
        "-T",
        "gateway",
        "node",
        "dist/index.js",
        "sessions",
        "--agent",
        course,
        "--json",
        "--limit",
        "200",
    )
    if result.returncode != 0:
        raise RuntimeError(f"gateway session query failed: {result.stderr[-800:]}")
    prefix = f"agent:{course}:openai-user:{course}-golden-set-{run_id.lower()}-"
    observed: dict[str, Any] = {}
    for row in json.loads(result.stdout).get("sessions", []):
        key = str(row.get("key", "")).casefold()
        if not key.startswith(prefix):
            continue
        question_id = key.removeprefix(prefix)
        observed[question_id] = {
            "provider": row.get("modelProvider"),
            "model": row.get("model"),
        }
    return dict(sorted(observed.items()))


def select_questions(
    golden: GoldenSet,
    *,
    only: list[str],
    difficulties: list[str],
) -> list[GoldenQuestion]:
    questions = list(golden.questions)
    if difficulties:
        questions = [question for question in questions if question.difficulty in difficulties]
    if only:
        known = {question.id for question in golden.questions}
        unknown = sorted(set(only) - known)
        if unknown:
            raise ValueError(f"unknown question id(s): {', '.join(unknown)}")
        questions = [question for question in questions if question.id in set(only)]
    if not questions:
        raise ValueError("no questions selected")
    return questions


def run_evaluation(args: argparse.Namespace, golden: GoldenSet, catalog: SourceCatalog) -> int:
    course = golden.course
    runs_dir = args.runs_dir or runs_dir_for(course)
    gateway_url = args.gateway_url.rstrip("/")
    token = os.environ.get("OPENCLAW_GATEWAY_TOKEN", "")
    if not token:
        fail("OPENCLAW_GATEWAY_TOKEN is not set in .env")
    model_env = f"OPENCLAW_{course.upper()}_MODEL"
    model = os.environ.get(model_env, "")
    if not model:
        fail(f"{model_env} is not set in .env")
    gateway_model = gateway_agent_model(course)

    questions = select_questions(
        golden,
        only=args.only,
        difficulties=args.difficulty,
    )

    gateway_client = httpx.Client(timeout=args.timeout + 30)

    run_id = new_run_id()
    run_started_at = isoformat_now()
    run_started_epoch = time.time()
    results: list[QuestionResult] = []
    windows: list[tuple[str, float, float]] = []
    interrupted = False

    print(
        f"run  {len(questions)} question(s) with {gateway_model} → {model} → "
        f"{relative_to_root(runs_dir)}/{run_id}.json"
    )
    try:
        for index, question in enumerate(questions, start=1):
            print(f"     [{index}/{len(questions)}] {question.id} …", end="", flush=True)
            started_at = isoformat_now()
            start_epoch = time.time()
            started_clock = time.perf_counter()
            answer, error, attempts = ask_gateway(
                gateway_client,
                gateway_url=gateway_url,
                token=token,
                gateway_model=gateway_model,
                user=f"{course}-golden-set-{run_id}-{question.id}",
                message=question.question,
                timeout=args.timeout,
                retries=args.retries,
                retry_delay=args.retry_delay,
            )
            latency = time.perf_counter() - started_clock
            finished_at = isoformat_now()
            end_epoch = time.time()

            citations = check_answer_citations(
                extract_citations(answer),
                catalog,
                question.citations,
            )
            score = score_answer(answer, question)
            results.append(
                QuestionResult(
                    id=question.id,
                    question=question.question,
                    language=question.language,
                    difficulty=question.difficulty,
                    concept_ids=question.concept_ids,
                    reference_answer=question.reference_answer,
                    answer=answer,
                    error=error,
                    attempts=attempts,
                    started_at=started_at,
                    finished_at=finished_at,
                    latency_seconds=latency,
                    score=score,
                    citations=tuple(citations),
                    tools=(),
                )
            )
            windows.append((question.id, start_epoch, end_epoch))
            status = "correct" if score.correct else "incorrect"
            if error:
                status = "error"
            print(
                f" {status}, coverage {score.coverage:.2f}, "
                f"{sum(1 for citation in citations if citation.valid)}/{len(citations)} citations, "
                f"{latency:.1f}s"
            )
            if index < len(questions) and args.pause > 0:
                time.sleep(args.pause)
    except KeyboardInterrupt:
        interrupted = True
        print("\n     interrupted; saving the completed questions")
    finally:
        gateway_client.close()

    audit_status: dict[str, Any] = {
        "ok": False,
        "error": "disabled by --no-audit" if args.no_audit else None,
        "events": 0,
    }
    if windows and not args.no_audit:
        try:
            events = read_audit_events(
                course,
                min(window[1] for window in windows) - 1.0,
                max(window[2] for window in windows) + 1.0,
            )
            assigned = assign_tools(windows, events)
            results = [replace(result, tools=assigned.get(result.id, ())) for result in results]
            audit_status = {"ok": True, "error": None, "events": len(events)}
            ok(f"audit log: {len(events)} MCP tool call(s) attributed to questions")
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            audit_status = {"ok": False, "error": str(exc), "events": 0}
            print(f"WARN audit unavailable: {exc}", file=sys.stderr)

    observed_models: dict[str, Any] = {}
    observed_error: str | None = None
    if results and not args.no_audit:
        try:
            observed_models = read_observed_models(course, run_id)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            observed_error = str(exc)
            print(f"WARN gateway session lookup unavailable: {exc}", file=sys.stderr)

    golden_metadata = golden.metadata()
    if golden.path is not None:
        golden_metadata["path"] = relative_to_root(golden.path)
    metadata: dict[str, Any] = {
        "course": course,
        "harness": {
            "name": f"{course}-golden-set",
            "version": HARNESS_VERSION,
            "manual": True,
        },
        "golden_set": golden_metadata,
        "model": {
            "provider": "ninerouter",
            "gateway": gateway_model,
            "configured": model,
            "observed": observed_models,
            "observed_error": observed_error,
        },
        "prompt": prompt_metadata(course),
        "gateway_config": {
            "path": relative_to_root(GATEWAY_CONFIG),
            "sha256": sha256_file(GATEWAY_CONFIG),
        },
        "atlas": git_metadata(),
        "audit": audit_status,
        "question_filter": {
            "only": args.only or None,
            "difficulty": args.difficulty or None,
        },
        "interrupted": interrupted,
        "timeout_seconds": args.timeout,
        "retries": args.retries,
    }
    record = RunRecord(
        schema=RUN_SCHEMA,
        run_id=run_id,
        started_at=run_started_at,
        finished_at=isoformat_now(),
        metadata=metadata,
        questions=tuple(results),
    )

    runs_dir.mkdir(parents=True, exist_ok=True)
    json_path = runs_dir / f"{run_id}.json"
    markdown_path = runs_dir / f"{run_id}.md"
    json_path.write_text(
        json.dumps(record.to_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    markdown_path.write_text(render_markdown(record), encoding="utf-8")

    summary = record.summary
    print()
    print(f"run {run_id} finished in {time.time() - run_started_epoch:.1f}s")
    print(
        f"     accuracy {summary.accuracy:.3f} ({summary.correct}/{summary.attempted}), "
        f"coverage {summary.mean_coverage:.3f}, "
        f"citation validity {summary.citation_validity:.3f}, "
        f"reference hit rate {summary.reference_hit_rate:.3f}"
    )
    print(
        f"     latency mean {summary.latency_mean:.2f}s, "
        f"p50 {summary.latency_p50:.2f}s, p95 {summary.latency_p95:.2f}s; "
        f"tools {summary.tool_calls}, failures {summary.failure_count}"
    )
    print(f"     json      {relative_to_root(json_path)}")
    print(f"     report    {relative_to_root(markdown_path)}")
    if summary.failures:
        print("     failures:")
        for failure in summary.failures:
            print(f"       - {failure}")

    if interrupted:
        return 130
    if summary.answered == 0:
        print(
            "FAIL: no answer was recorded; check the stack and gateway configuration",
            file=sys.stderr,
        )
        return 1
    if not audit_status["ok"] and not args.no_audit:
        print(
            "FAIL: the run was saved, but tool use could not be read from the audit log",
            file=sys.stderr,
        )
        return 1
    return 0


def report_command(args: argparse.Namespace) -> int:
    data = json.loads(args.run_file.read_text(encoding="utf-8"))
    record = RunRecord.from_dict(data)
    markdown = render_markdown(record)
    if args.write:
        path = args.run_file.with_suffix(".md")
        path.write_text(markdown, encoding="utf-8")
        ok(f"wrote {relative_to_root(path)}")
    else:
        print(markdown)
    return 0


def compare_command(args: argparse.Namespace) -> int:
    records = [
        RunRecord.from_dict(json.loads(path.read_text(encoding="utf-8"))) for path in args.run_files
    ]
    print(render_comparison(records))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Manual per-course golden-set evaluation (not a CI pass/fail test).",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_connection_options(subparser: argparse.ArgumentParser) -> None:
        subparser.add_argument(
            "--study-url",
            default=os.environ.get("ATLAS_STUDY_URL", "http://127.0.0.1:8000"),
        )
        subparser.add_argument(
            "--gateway-url",
            default=os.environ.get("OPENCLAW_GATEWAY_URL", "http://127.0.0.1:18789"),
        )
        subparser.add_argument(
            "--course",
            choices=COURSE_CODES,
            default=None,
            help="course to evaluate; defaults to the course in --golden-set or ada",
        )
        subparser.add_argument(
            "--golden-set",
            type=Path,
            default=None,
            help="path to the golden set YAML; defaults to evals/<course>/golden-set.yaml",
        )

    check_parser = subparsers.add_parser(
        "check",
        help="validate reference titles, pages, and quotes without calling a model",
    )
    add_connection_options(check_parser)

    run_parser = subparsers.add_parser("run", help="run the golden set through the course tutor")
    add_connection_options(run_parser)
    run_parser.add_argument(
        "--runs-dir",
        type=Path,
        default=None,
        help="directory for saved runs; defaults to evals/<course>/runs",
    )
    run_parser.add_argument("--timeout", type=float, default=300.0)
    run_parser.add_argument("--retries", type=int, default=2)
    run_parser.add_argument("--retry-delay", type=float, default=5.0)
    run_parser.add_argument("--pause", type=float, default=1.0)
    run_parser.add_argument("--only", action="append", default=[], metavar="QUESTION_ID")
    run_parser.add_argument(
        "--difficulty",
        action="append",
        default=[],
        choices=DIFFICULTIES,
    )
    run_parser.add_argument(
        "--skip-reference-check",
        action="store_true",
        help="run even when a reference citation does not match the live stack",
    )
    run_parser.add_argument(
        "--no-audit",
        action="store_true",
        help="skip the study audit log and gateway session lookups",
    )

    report_parser = subparsers.add_parser(
        "report",
        help="re-render a saved run's Markdown report",
    )
    report_parser.add_argument("run_file", type=Path)
    report_parser.add_argument("--write", action="store_true")

    compare_parser = subparsers.add_parser(
        "compare",
        help="compare saved runs side by side",
    )
    compare_parser.add_argument("run_files", type=Path, nargs="+")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    load_dotenv(ROOT / ".env")

    try:
        if args.command == "compare":
            return compare_command(args)
        if args.command == "report":
            return report_command(args)

        golden_path = args.golden_set or golden_set_path(
            cast(Course, args.course) if args.course is not None else DEFAULT_COURSE
        )
        golden = load_golden_set(golden_path)
        if args.course is not None and args.course != golden.course:
            fail(
                f"--course {args.course} does not match the golden set course "
                f"{golden.course!r} in {golden_path}"
            )
        if args.command == "run":
            args.runs_dir = args.runs_dir or runs_dir_for(golden.course)
        password = read_password()
        if not password:
            fail("set ATLAS_E2E_PASSWORD or provide secrets/admin_password.txt")
        client, _csrf = login(
            args.study_url.rstrip("/"),
            os.environ.get("ATLAS_ADMIN_USERNAME", "student"),
            password,
        )
        try:
            catalog = fetch_catalog(client)
            checks = check_references(client, golden, catalog)
            failed = [check for check in checks if check.status != "ok"]
            if failed:
                print(
                    f"\n{len(failed)} reference citation(s) do not match the live stack.",
                    file=sys.stderr,
                )
                if args.command == "check" or not args.skip_reference_check:
                    return 1
            else:
                ok(
                    f"golden set v{golden.version}: {len(golden.questions)} questions, "
                    f"all {len(checks)} reference citations match"
                )
            if args.command == "check":
                return 0
            return run_evaluation(args, golden, catalog)
        finally:
            client.close()
    except KeyboardInterrupt:
        return 130
    except (OSError, RuntimeError, ValueError, httpx.HTTPError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
