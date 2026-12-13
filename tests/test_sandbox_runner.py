from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

from atlas.sandbox_runner import (
    ContainerOutcome,
    DockerEngineError,
    DockerSandbox,
    ExerciseCatalog,
    ExerciseEntry,
    RunnerSettings,
    classify_outcome,
    create_runner_app,
)
from tests.conftest import REPO_ROOT

GUARD_DIR = REPO_ROOT / "docker" / "sandbox"


def runner_settings(tmp_path: Path, **overrides: Any) -> RunnerSettings:
    values: dict[str, Any] = {
        "image": "atlas-sandbox:test",
        "exercises_dir": tmp_path,
        "docker_socket": str(tmp_path / "docker.sock"),
        "run_timeout_seconds": 5.0,
        "memory_bytes": 256 * 1024 * 1024,
        "cpus": 0.5,
        "pids_limit": 64,
        "max_code_bytes": 8000,
        "tmpfs_bytes": 16 * 1024 * 1024,
    }
    values.update(overrides)
    return RunnerSettings(**values)


def make_catalog(tmp_path: Path) -> ExerciseCatalog:
    tests_dir = tmp_path / "ada.demo" / "tests"
    tests_dir.mkdir(parents=True)
    (tests_dir / "test_demo.py").write_text(
        "def test_one():\n    assert True\n\n\ndef test_two():\n    assert True\n",
        encoding="utf-8",
    )
    (tmp_path / "ada.no-tests").mkdir()
    (tmp_path / "not a valid name").mkdir()
    return ExerciseCatalog(tmp_path)


class FakeDockerSandbox:
    def __init__(self, outcome: ContainerOutcome | None = None) -> None:
        self.outcome = outcome or ContainerOutcome(
            exit_code=0,
            output="3 passed in 0.01s",
            timed_out=False,
            oom_killed=False,
            duration_ms=17,
        )
        self.calls: list[tuple[ExerciseEntry, str]] = []
        self.error: Exception | None = None

    async def ping(self) -> bool:
        return True

    async def run(self, entry: ExerciseEntry, code: str) -> ContainerOutcome:
        self.calls.append((entry, code))
        if self.error is not None:
            raise self.error
        return self.outcome


def test_catalog_only_exposes_directories_with_valid_ids_and_tests(tmp_path: Path) -> None:
    catalog = make_catalog(tmp_path)

    assert len(catalog) == 1
    entry = catalog.get("ada.demo")
    assert entry is not None
    assert entry.test_count == 2
    assert catalog.get("../ada.demo") is None
    assert catalog.get("ada.no-tests") is None


def test_classification_reports_pass_fail_timeout_and_violations() -> None:
    passed = classify_outcome(
        ContainerOutcome(0, "3 passed in 0.2s", False, False, 200),
        test_count=3,
        timeout_seconds=5,
        memory_bytes=256 * 1024 * 1024,
    )
    assert passed.status == "passed"
    assert passed.tests_passed == 3
    assert passed.feedback == "All 3 hidden tests passed."
    assert passed.feedback_code == "passed"

    failed = classify_outcome(
        ContainerOutcome(1, "1 passed, 2 failed in 0.2s", False, False, 200),
        test_count=3,
        timeout_seconds=5,
        memory_bytes=256 * 1024 * 1024,
    )
    assert failed.status == "failed"
    assert failed.feedback_code == "tests_failed"
    assert failed.tests_passed == 1
    assert failed.tests_failed == 2
    assert "2 of 3 hidden tests failed" in failed.feedback
    assert "assert" not in failed.feedback
    assert "test_demo" not in failed.feedback

    timed_out = classify_outcome(
        ContainerOutcome(137, "", True, False, 5000),
        test_count=3,
        timeout_seconds=5,
        memory_bytes=256 * 1024 * 1024,
    )
    assert timed_out.status == "timeout"
    assert "5 s sandbox time limit" in timed_out.feedback
    assert timed_out.feedback_code == "timeout"

    network = classify_outcome(
        ContainerOutcome(
            97,
            "ATLAS_SANDBOX_VIOLATION:network\n",
            False,
            False,
            10,
        ),
        test_count=3,
        timeout_seconds=5,
        memory_bytes=256 * 1024 * 1024,
    )
    assert network.status == "violation"
    assert network.feedback == "Network access is disabled in the code sandbox."
    assert network.feedback_code == "network"
    assert "ATLAS_SANDBOX_VIOLATION" not in network.feedback

    process = classify_outcome(
        ContainerOutcome(
            97,
            "ATLAS_SANDBOX_VIOLATION:process\n",
            False,
            False,
            10,
        ),
        test_count=3,
        timeout_seconds=5,
        memory_bytes=256 * 1024 * 1024,
    )
    assert process.status == "violation"
    assert "shell commands" in process.feedback

    out_of_memory = classify_outcome(
        ContainerOutcome(137, "", False, True, 500),
        test_count=3,
        timeout_seconds=5,
        memory_bytes=256 * 1024 * 1024,
    )
    assert out_of_memory.status == "violation"
    assert "256 MB" in out_of_memory.feedback


def test_exit_zero_without_every_test_passing_is_not_a_pass() -> None:
    bypass = classify_outcome(
        ContainerOutcome(0, "no tests ran in 0.00s", False, False, 5),
        test_count=3,
        timeout_seconds=5,
        memory_bytes=256 * 1024 * 1024,
    )

    assert bypass.status == "error"
    assert bypass.feedback_code == "tests_not_run"
    assert bypass.tests_passed == 0
    assert bypass.tests_failed == 3
    assert "did not finish" in bypass.feedback

    partial = classify_outcome(
        ContainerOutcome(0, "1 passed in 0.01s", False, False, 5),
        test_count=3,
        timeout_seconds=5,
        memory_bytes=256 * 1024 * 1024,
    )

    assert partial.status == "error"
    assert partial.feedback_code == "tests_not_run"
    assert partial.tests_passed == 1
    assert partial.tests_failed == 2


async def test_runner_rejects_unregistered_and_malformed_submissions(
    tmp_path: Path,
) -> None:
    settings = runner_settings(tmp_path)
    catalog = make_catalog(tmp_path)
    docker = FakeDockerSandbox()
    app = create_runner_app(settings, catalog=catalog, sandbox=docker)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://runner",
    ) as client:
        unknown = await client.post(
            "/v1/run",
            json={"exercise_id": "ada.unknown", "code": "print('hello')"},
        )
        assert unknown.status_code == 404
        assert unknown.json()["detail"]["code"] == "sandbox.exercise_not_registered"

        extra = await client.post(
            "/v1/run",
            json={
                "exercise_id": "ada.demo",
                "code": "print('hello')",
                "image": "evil",
            },
        )
        assert extra.status_code == 422

        too_large = await client.post(
            "/v1/run",
            json={"exercise_id": "ada.demo", "code": "x" * 9000},
        )
        assert too_large.status_code == 422
        assert too_large.json()["detail"]["code"] == "sandbox.code_too_large"

        null_byte = await client.post(
            "/v1/run",
            json={"exercise_id": "ada.demo", "code": "x = 1\x00"},
        )
        assert null_byte.status_code == 422
        assert null_byte.json()["detail"]["code"] == "sandbox.code_invalid"

        syntax = await client.post(
            "/v1/run",
            json={"exercise_id": "ada.demo", "code": "def broken(:\n    pass\n"},
        )
        assert syntax.status_code == 200
        assert syntax.json()["status"] == "syntax_error"
        assert syntax.json()["feedback_code"] == "syntax_error"
        assert syntax.json()["feedback"].startswith("Line 1:")

        rejected = await client.post(
            "/v1/run",
            json={"exercise_id": "../etc/passwd", "code": "print('hello')"},
        )
        assert rejected.status_code == 404

    assert docker.calls == []


async def test_runner_runs_a_registered_exercise_and_sanitizes_output(
    tmp_path: Path,
) -> None:
    settings = runner_settings(tmp_path)
    catalog = make_catalog(tmp_path)
    docker = FakeDockerSandbox(
        ContainerOutcome(
            exit_code=1,
            output=(
                "FAILED test_demo.py::test_two - AssertionError: secret expected 42\n"
                "1 passed, 1 failed in 0.05s\n"
            ),
            timed_out=False,
            oom_killed=False,
            duration_ms=52,
        )
    )
    app = create_runner_app(settings, catalog=catalog, sandbox=docker)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://runner",
    ) as client:
        response = await client.post(
            "/v1/run",
            json={
                "exercise_id": "ada.demo",
                "code": "def answer():\n    return 41\n",
            },
        )

    assert response.status_code == 200
    assert response.json() == {
        "status": "failed",
        "feedback": "1 of 2 hidden tests failed. Review the requirements and try again.",
        "feedback_code": "tests_failed",
        "tests_passed": 1,
        "tests_failed": 1,
        "duration_ms": 52,
    }
    assert len(docker.calls) == 1
    entry, code = docker.calls[0]
    assert entry.exercise_id == "ada.demo"
    assert code == "def answer():\n    return 41\n"
    assert "secret expected 42" not in response.text
    assert "test_demo" not in response.text


async def test_runner_reports_docker_internals_only_in_logs(tmp_path: Path) -> None:
    settings = runner_settings(tmp_path)
    catalog = make_catalog(tmp_path)
    docker = FakeDockerSandbox()
    docker.error = DockerEngineError("/var/run/docker.sock permission denied")
    app = create_runner_app(settings, catalog=catalog, sandbox=docker)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://runner",
    ) as client:
        response = await client.post(
            "/v1/run",
            json={"exercise_id": "ada.demo", "code": "print('hello')"},
        )

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "sandbox.unavailable"
    assert "permission denied" not in response.text
    assert "docker.sock" not in response.text


async def test_docker_sandbox_hardens_every_container(tmp_path: Path) -> None:
    settings = runner_settings(tmp_path)
    catalog = make_catalog(tmp_path)
    entry = catalog.get("ada.demo")
    assert entry is not None
    requests: list[httpx.Request] = []
    creates: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST" and request.url.path.endswith("/containers/create"):
            creates.append(json.loads(request.content))
            return httpx.Response(201, json={"Id": "container-1"})
        if request.method == "POST" and request.url.path.endswith("/start"):
            return httpx.Response(204)
        if request.method == "GET" and request.url.path.endswith("/json"):
            return httpx.Response(
                200,
                json={
                    "State": {
                        "Running": False,
                        "ExitCode": 1,
                        "OOMKilled": False,
                    }
                },
            )
        if request.method == "GET" and request.url.path.endswith("/logs"):
            return httpx.Response(200, content=b"1 passed, 1 failed in 0.01s")
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(404)

    sandbox = DockerSandbox(
        settings,
        catalog,
        transport=httpx.MockTransport(handler),
    )
    outcome = await sandbox.run(entry, "def answer():\n    return 42\n")

    assert outcome.exit_code == 1
    assert "1 failed" in outcome.output
    assert len(creates) == 1
    created = creates[0]
    assert created["Image"] == "atlas-sandbox:test"
    assert created["Cmd"] == ["python", "/opt/atlas/run_sandbox.py"]
    assert created["User"] == "65534:65534"
    assert created["WorkingDir"] == "/work"
    assert created["NetworkDisabled"] is True
    env = "\n".join(created["Env"])
    assert "ATLAS_EXERCISE_ID=ada.demo" in env
    assert "ATLAS_STUDENT_CODE=def answer" in env
    assert "DOCKER_HOST" not in env
    assert "docker.sock" not in env

    host = created["HostConfig"]
    assert host["NetworkMode"] == "none"
    assert host["ReadonlyRootfs"] is True
    assert set(host["Tmpfs"]) == {"/tmp", "/work"}
    assert all("rw" in value for value in host["Tmpfs"].values())
    assert host["Memory"] == 256 * 1024 * 1024
    assert host["MemorySwap"] == 256 * 1024 * 1024
    assert host["NanoCpus"] == 500_000_000
    assert host["PidsLimit"] == 64
    assert host["CapDrop"] == ["ALL"]
    assert host["SecurityOpt"] == ["no-new-privileges:true"]
    assert host["IpcMode"] == "private"
    assert "Binds" not in host
    assert "Mounts" not in host

    container_paths = [
        request.url.path for request in requests if "/containers/" in request.url.path
    ]
    assert any(path.endswith("/containers/container-1") for path in container_paths)
    assert not any("evil" in path for path in container_paths)
    assert requests[-1].method == "DELETE"
    assert requests[-1].url.params["force"] == "1"


def _run_guarded(code: str) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "PYTHONPATH": str(GUARD_DIR),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    return subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )


def test_guard_allows_normal_student_code() -> None:
    result = _run_guarded("print(sum(range(5)))")

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "10"


def test_guard_blocks_socket_access_with_a_distinct_marker() -> None:
    result = _run_guarded("import socket\nsocket.socket()\n")

    assert result.returncode == 97
    assert "ATLAS_SANDBOX_VIOLATION:network" in result.stderr


def test_guard_writes_the_marker_around_pytest_style_fd_capture() -> None:
    code = (
        "import os\n"
        "devnull = os.open(os.devnull, os.O_WRONLY)\n"
        "os.dup2(devnull, 2)\n"
        "import socket\n"
        "socket.socket()\n"
    )
    result = _run_guarded(code)

    assert result.returncode == 97
    assert "ATLAS_SANDBOX_VIOLATION:network" in result.stderr


@pytest.mark.parametrize(
    "code",
    [
        "import os\nos.system('true')\n",
        "import subprocess\nsubprocess.run(['true'])\n",
        "import os\nos.fork()\n",
    ],
)
def test_guard_blocks_shell_and_process_launching(code: str) -> None:
    result = _run_guarded(code)

    assert result.returncode == 97
    assert "ATLAS_SANDBOX_VIOLATION:process" in result.stderr
