"""Isolated runner service for registered pytest exercises.

This module is imported by ``uvicorn`` inside the dedicated runner image. It is
the only Atlas process that receives the Docker socket. The browser API and the
study service reach it over the internal ``sandbox`` network and can only name a
registered exercise and submit source code; they cannot choose an image,
command, mount, network, or test path.

Every run creates a fresh container with:

* no network namespace access,
* a read-only root filesystem,
* writable ``tmpfs`` mounts for the solution and temporary files,
* a non-root user,
* dropped capabilities and ``no-new-privileges``,
* CPU, memory, process, and wall-clock limits.

Raw pytest output never leaves this service. Failures, timeouts, and guard
violations are reduced to short, non-leaking feedback strings.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import logging
import os
import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger("atlas.sandbox_runner")

EXERCISE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{0,80}$")
SANDBOX_USER = "65534:65534"
SANDBOX_VIOLATION_MARKER = "ATLAS_SANDBOX_VIOLATION"
DOCKER_API_VERSION = "v1.44"
FEEDBACK_MAX = 500


@dataclass(frozen=True)
class RunnerSettings:
    image: str
    exercises_dir: Path
    docker_socket: str
    run_timeout_seconds: float
    memory_bytes: int
    cpus: float
    pids_limit: int
    max_code_bytes: int
    tmpfs_bytes: int

    @classmethod
    def from_env(cls) -> RunnerSettings:
        def number(name: str, default: float, *, minimum: float) -> float:
            raw = os.environ.get(name, "").strip()
            try:
                value = float(raw) if raw else default
            except ValueError as exc:
                raise ValueError(f"{name} must be a number") from exc
            if value < minimum:
                raise ValueError(f"{name} must be at least {minimum:g}")
            return value

        def integer(name: str, default: int, *, minimum: int) -> int:
            value = int(number(name, float(default), minimum=float(minimum)))
            return value

        max_code_bytes = integer("ATLAS_SANDBOX_MAX_CODE_BYTES", 8000, minimum=100)
        run_timeout = number("ATLAS_SANDBOX_RUN_TIMEOUT_SECONDS", 15.0, minimum=0.1)
        return cls(
            image=os.environ.get("ATLAS_SANDBOX_IMAGE", "atlas-sandbox:0.1.0"),
            exercises_dir=Path(
                os.environ.get("ATLAS_SANDBOX_EXERCISES_DIR", "/opt/atlas/exercises")
            ),
            docker_socket=os.environ.get("ATLAS_SANDBOX_DOCKER_SOCKET", "/var/run/docker.sock"),
            run_timeout_seconds=run_timeout,
            memory_bytes=integer(
                "ATLAS_SANDBOX_MEMORY_BYTES", 256 * 1024 * 1024, minimum=32 * 1024 * 1024
            ),
            cpus=number("ATLAS_SANDBOX_CPUS", 0.5, minimum=0.1),
            pids_limit=integer("ATLAS_SANDBOX_PIDS_LIMIT", 64, minimum=8),
            max_code_bytes=max_code_bytes,
            tmpfs_bytes=integer("ATLAS_SANDBOX_TMPFS_BYTES", 16 * 1024 * 1024, minimum=1024 * 1024),
        )


@dataclass(frozen=True)
class ExerciseEntry:
    exercise_id: str
    tests_dir: Path
    test_count: int


class ExerciseCatalog:
    """The allowlist is the set of exercise directories baked into the image."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.entries: dict[str, ExerciseEntry] = {}
        if not root.is_dir():
            logger.warning("sandbox exercise directory is missing path=%s", root)
            return
        for candidate in sorted(root.iterdir()):
            if not candidate.is_dir() or EXERCISE_ID_RE.fullmatch(candidate.name) is None:
                continue
            tests_dir = candidate / "tests"
            if not tests_dir.is_dir():
                continue
            self.entries[candidate.name] = ExerciseEntry(
                exercise_id=candidate.name,
                tests_dir=tests_dir,
                test_count=_count_tests(tests_dir),
            )

    def get(self, exercise_id: str) -> ExerciseEntry | None:
        return self.entries.get(exercise_id)

    def __len__(self) -> int:
        return len(self.entries)


def _count_tests(tests_dir: Path) -> int:
    count = 0
    for path in sorted(tests_dir.glob("test_*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue
        count += sum(
            1
            for node in tree.body
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            and node.name.startswith("test_")
        )
    return count


@dataclass(frozen=True)
class ContainerOutcome:
    exit_code: int | None
    output: str
    timed_out: bool
    oom_killed: bool
    duration_ms: int


class DockerEngineError(Exception):
    """A technical Docker failure; the API maps it to a generic service error."""


class DockerSandbox:
    """Minimal Docker Engine client over the Unix socket.

    Only this class talks to Docker. It never accepts an image, command, bind,
    mount, or network from an HTTP caller.
    """

    def __init__(
        self,
        settings: RunnerSettings,
        catalog: ExerciseCatalog,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.catalog = catalog
        self.transport = transport or httpx.AsyncHTTPTransport(uds=settings.docker_socket)

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url="http://docker",
            transport=self.transport,
            timeout=httpx.Timeout(self.settings.run_timeout_seconds + 10.0, connect=5.0),
        )

    async def ping(self) -> bool:
        try:
            async with self._client() as client:
                response = await client.get("/_ping")
            return response.status_code == 200
        except httpx.HTTPError:
            return False

    async def run(self, entry: ExerciseEntry, code: str) -> ContainerOutcome:
        name = f"atlas-sandbox-{uuid.uuid4().hex[:20]}"
        container_id: str | None = None
        started = time.monotonic()
        timed_out = False
        exit_code: int | None = None
        oom_killed = False
        try:
            async with self._client() as client:
                container_id = await self._create(client, name, entry, code)
                await self._start(client, container_id)
                deadline = started + self.settings.run_timeout_seconds
                while time.monotonic() < deadline:
                    state = await self._inspect(client, container_id)
                    if not state.get("Running", False):
                        exit_code = _integer(state.get("ExitCode"))
                        oom_killed = bool(state.get("OOMKilled", False))
                        break
                    await asyncio.sleep(0.05)
                else:
                    timed_out = True
                    await self._kill(client, container_id)
                    state = await self._wait_stopped(client, container_id)
                    exit_code = _integer(state.get("ExitCode"))
                    oom_killed = bool(state.get("OOMKilled", False))
                output = await self._logs(client, container_id)
        except DockerEngineError:
            raise
        except httpx.HTTPError as exc:
            raise DockerEngineError(f"Docker API request failed: {exc}") from exc
        finally:
            if container_id is not None:
                await self._remove(container_id)
        return ContainerOutcome(
            exit_code=exit_code,
            output=output,
            timed_out=timed_out,
            oom_killed=oom_killed,
            duration_ms=max(0, int((time.monotonic() - started) * 1000)),
        )

    async def _create(
        self,
        client: httpx.AsyncClient,
        name: str,
        entry: ExerciseEntry,
        code: str,
    ) -> str:
        tmpfs_options = f"rw,noexec,nosuid,size={self.settings.tmpfs_bytes},mode=1777"
        body = {
            "Image": self.settings.image,
            "Cmd": ["python", "/opt/atlas/run_sandbox.py"],
            "Env": [
                f"ATLAS_EXERCISE_ID={entry.exercise_id}",
                f"ATLAS_STUDENT_CODE={code}",
                "PYTHONPATH=/opt/atlas/guard:/work",
                "PYTHONDONTWRITEBYTECODE=1",
                "PYTHONHASHSEED=0",
                "HOME=/tmp",
            ],
            "WorkingDir": "/work",
            "Tty": True,
            "NetworkDisabled": True,
            "User": SANDBOX_USER,
            "HostConfig": {
                "NetworkMode": "none",
                "ReadonlyRootfs": True,
                "Tmpfs": {"/tmp": tmpfs_options, "/work": tmpfs_options},
                "Memory": self.settings.memory_bytes,
                "MemorySwap": self.settings.memory_bytes,
                "NanoCpus": int(self.settings.cpus * 1_000_000_000),
                "PidsLimit": self.settings.pids_limit,
                "CapDrop": ["ALL"],
                "SecurityOpt": ["no-new-privileges:true"],
                "IpcMode": "private",
            },
        }
        response = await client.post(
            f"/{DOCKER_API_VERSION}/containers/create",
            params={"name": name},
            json=body,
        )
        if response.status_code >= 400:
            raise DockerEngineError(
                f"container create failed HTTP {response.status_code}: {response.text[:300]}"
            )
        container_id = response.json().get("Id")
        if not isinstance(container_id, str) or not container_id:
            raise DockerEngineError("container create returned no id")
        return container_id

    async def _start(self, client: httpx.AsyncClient, container_id: str) -> None:
        response = await client.post(f"/{DOCKER_API_VERSION}/containers/{container_id}/start")
        if response.status_code >= 400 and response.status_code != 304:
            raise DockerEngineError(
                f"container start failed HTTP {response.status_code}: {response.text[:300]}"
            )

    async def _inspect(self, client: httpx.AsyncClient, container_id: str) -> dict[str, Any]:
        response = await client.get(f"/{DOCKER_API_VERSION}/containers/{container_id}/json")
        if response.status_code >= 400:
            raise DockerEngineError(f"container inspect failed HTTP {response.status_code}")
        body = response.json()
        state = body.get("State") if isinstance(body, dict) else None
        return state if isinstance(state, dict) else {}

    async def _wait_stopped(self, client: httpx.AsyncClient, container_id: str) -> dict[str, Any]:
        deadline = time.monotonic() + 2.0
        state: dict[str, Any] = {}
        while time.monotonic() < deadline:
            state = await self._inspect(client, container_id)
            if not state.get("Running", False):
                return state
            await asyncio.sleep(0.05)
        return state

    async def _kill(self, client: httpx.AsyncClient, container_id: str) -> None:
        with contextlib.suppress(httpx.HTTPError):
            await client.post(f"/{DOCKER_API_VERSION}/containers/{container_id}/kill")

    async def _logs(self, client: httpx.AsyncClient, container_id: str) -> str:
        try:
            response = await client.get(
                f"/{DOCKER_API_VERSION}/containers/{container_id}/logs",
                params={"stdout": "1", "stderr": "1", "tail": "200"},
            )
        except httpx.HTTPError:
            return ""
        if response.status_code >= 400:
            return ""
        return response.content.decode("utf-8", errors="replace")[:20000]

    async def _remove(self, container_id: str) -> None:
        try:
            async with self._client() as client:
                await client.delete(
                    f"/{DOCKER_API_VERSION}/containers/{container_id}",
                    params={"force": "1", "v": "1"},
                )
        except httpx.HTTPError:
            logger.warning("sandbox container cleanup failed id=%s", container_id)


def _integer(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return int(value)


@dataclass(frozen=True)
class RunResult:
    status: str
    feedback: str
    tests_passed: int
    tests_failed: int
    duration_ms: int
    feedback_code: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "feedback": self.feedback[:FEEDBACK_MAX],
            "feedback_code": self.feedback_code,
            "tests_passed": self.tests_passed,
            "tests_failed": self.tests_failed,
            "duration_ms": self.duration_ms,
        }


def classify_outcome(
    outcome: ContainerOutcome,
    *,
    test_count: int,
    timeout_seconds: float,
    memory_bytes: int,
) -> RunResult:
    passed, failed = _pytest_counts(outcome.output)
    total = max(test_count, passed + failed)
    failed_count = max(0, total - passed)
    duration = outcome.duration_ms

    if outcome.timed_out:
        return RunResult(
            "timeout",
            f"Your code exceeded the {timeout_seconds:g} s sandbox time limit.",
            passed,
            failed_count,
            duration,
            feedback_code="timeout",
        )
    if outcome.oom_killed:
        return RunResult(
            "violation",
            f"Your code exceeded the {memory_bytes // (1024 * 1024)} MB memory limit.",
            passed,
            failed_count,
            duration,
            feedback_code="memory",
        )
    if outcome.exit_code == 97:
        if f"{SANDBOX_VIOLATION_MARKER}:network" in outcome.output:
            feedback = "Network access is disabled in the code sandbox."
            feedback_code = "network"
        elif f"{SANDBOX_VIOLATION_MARKER}:process" in outcome.output:
            feedback = "Starting processes or shell commands is disabled in the code sandbox."
            feedback_code = "process"
        else:
            feedback = "The code sandbox stopped a forbidden operation."
            feedback_code = "forbidden"
        return RunResult(
            "violation",
            feedback,
            passed,
            failed_count,
            duration,
            feedback_code=feedback_code,
        )
    if outcome.exit_code == 0:
        # A solution can call os._exit(0) during collection or between tests,
        # before pytest reports a complete run. Exit zero without every hidden
        # test passing is not a pass.
        if passed != total:
            return RunResult(
                "error",
                "The hidden tests did not finish. Make sure your solution defines "
                "the requested function and does not exit the interpreter.",
                passed,
                failed_count,
                duration,
                feedback_code="tests_not_run",
            )
        return RunResult(
            "passed",
            f"All {passed} hidden tests passed.",
            passed,
            0,
            duration,
            feedback_code="passed",
        )
    if failed:
        return RunResult(
            "failed",
            f"{failed} of {max(total, failed)} hidden tests failed. "
            "Review the requirements and try again.",
            passed,
            failed,
            duration,
            feedback_code="tests_failed",
        )
    if outcome.exit_code == 5:
        return RunResult(
            "error",
            "The exercise has no runnable hidden tests.",
            passed,
            0,
            duration,
            feedback_code="no_tests",
        )
    if outcome.exit_code in (2, 3, 4):
        return RunResult(
            "error",
            "The hidden tests could not run. Check that your solution defines "
            "the requested function, then try again.",
            passed,
            0,
            duration,
            feedback_code="test_setup",
        )
    return RunResult(
        "failed",
        "The hidden tests did not pass. Review the requirements and try again.",
        passed,
        max(1, failed_count),
        duration,
        feedback_code="failed",
    )


_PASSED_RE = re.compile(r"(\d+)\s+passed")
_FAILED_RE = re.compile(r"(\d+)\s+failed")
_ERROR_RE = re.compile(r"(\d+)\s+errors?")


def _pytest_counts(output: str) -> tuple[int, int]:
    passed = _last_int(_PASSED_RE, output)
    failed = _last_int(_FAILED_RE, output) + _last_int(_ERROR_RE, output)
    return passed, failed


def _last_int(pattern: re.Pattern[str], text: str) -> int:
    matches = pattern.findall(text)
    return int(matches[-1]) if matches else 0


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exercise_id: str = Field(min_length=1, max_length=81)
    # Hard transport guard. The configured byte limit is enforced below because
    # UTF-8 characters can occupy more than one byte.
    code: str = Field(min_length=1, max_length=20000)


class RunResponse(BaseModel):
    status: str
    feedback: str
    feedback_code: str = ""
    tests_passed: int
    tests_failed: int
    duration_ms: int


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    exercises: int
    docker: bool


def create_runner_app(
    settings: RunnerSettings | None = None,
    *,
    catalog: ExerciseCatalog | None = None,
    sandbox: DockerSandbox | None = None,
) -> FastAPI:
    runner_settings = settings or RunnerSettings.from_env()
    exercise_catalog = catalog or ExerciseCatalog(runner_settings.exercises_dir)
    runner = sandbox or DockerSandbox(runner_settings, exercise_catalog)

    app = FastAPI(
        title="ATLAS code sandbox runner",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = runner_settings
    app.state.catalog = exercise_catalog
    app.state.sandbox = runner

    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            service="atlas-sandbox",
            version="0.1.0",
            exercises=len(exercise_catalog),
            docker=await runner.ping(),
        )

    @app.post("/v1/run", response_model=RunResponse)
    async def run(payload: RunRequest) -> RunResponse:
        entry = exercise_catalog.get(payload.exercise_id)
        if entry is None:
            raise HTTPException(
                status_code=404,
                detail={
                    "code": "sandbox.exercise_not_registered",
                    "message": "This exercise is not registered in the sandbox.",
                },
            )
        code = payload.code
        if len(code.encode("utf-8")) > runner_settings.max_code_bytes:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "sandbox.code_too_large",
                    "message": "The submitted code is too large for the sandbox.",
                },
            )
        if "\x00" in code:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "sandbox.code_invalid",
                    "message": "The submitted code contains a null byte.",
                },
            )
        try:
            compile(code, "solution.py", "exec")
        except SyntaxError as exc:
            line = exc.lineno or 1
            message = (exc.msg or "invalid syntax").strip()
            return RunResponse(
                status="syntax_error",
                feedback=f"Line {line}: {message}",
                feedback_code="syntax_error",
                tests_passed=0,
                tests_failed=entry.test_count,
                duration_ms=0,
            )
        except ValueError:
            return RunResponse(
                status="syntax_error",
                feedback="The submitted code cannot be read.",
                feedback_code="syntax_error",
                tests_passed=0,
                tests_failed=entry.test_count,
                duration_ms=0,
            )
        except (MemoryError, RecursionError, OverflowError):
            return RunResponse(
                status="syntax_error",
                feedback="The submitted code is too complex for the sandbox.",
                feedback_code="syntax_error",
                tests_passed=0,
                tests_failed=entry.test_count,
                duration_ms=0,
            )

        try:
            outcome = await runner.run(entry, code)
        except DockerEngineError as exc:
            logger.warning("sandbox run failed exercise=%s error=%s", entry.exercise_id, exc)
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "sandbox.unavailable",
                    "message": "The sandbox could not start an isolated container.",
                },
            ) from exc
        result = classify_outcome(
            outcome,
            test_count=entry.test_count,
            timeout_seconds=runner_settings.run_timeout_seconds,
            memory_bytes=runner_settings.memory_bytes,
        )
        logger.info(
            "sandbox run exercise=%s status=%s tests_passed=%s tests_failed=%s duration_ms=%s",
            entry.exercise_id,
            result.status,
            result.tests_passed,
            result.tests_failed,
            result.duration_ms,
        )
        return RunResponse(**result.as_dict())

    return app


app = create_runner_app()


__all__ = [
    "DockerEngineError",
    "DockerSandbox",
    "ExerciseCatalog",
    "ExerciseEntry",
    "RunResult",
    "RunnerSettings",
    "classify_outcome",
    "create_runner_app",
]
