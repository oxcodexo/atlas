"""HTTP client for the isolated sandbox runner.

The study service never owns a Docker socket. It sends one registered exercise
id plus the student's source to the runner, which is the only process allowed to
start containers. The runner response is intentionally narrow: a status, a
short feedback string, test counts, and a duration. Raw pytest output stays in
the runner so hidden tests and their expected values cannot leak through the
quiz API.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, cast, get_args

import httpx

from atlas.config import Settings

SandboxStatus = Literal[
    "passed",
    "failed",
    "timeout",
    "violation",
    "syntax_error",
    "error",
]
SANDBOX_STATUSES = get_args(SandboxStatus)
SANDBOX_FEEDBACK_MAX = 500


class SandboxError(Exception):
    """A stable diagnostic raised when a sandbox run cannot be graded."""

    def __init__(self, code: str, message: str, *, status_code: int = 502) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


@dataclass(frozen=True)
class SandboxResult:
    status: SandboxStatus
    feedback: str
    tests_passed: int
    tests_failed: int
    duration_ms: int
    feedback_code: str = ""

    @property
    def passed(self) -> bool:
        return self.status == "passed"

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "status": self.status,
            "feedback": self.feedback,
            "tests_passed": self.tests_passed,
            "tests_failed": self.tests_failed,
            "duration_ms": self.duration_ms,
        }
        if self.feedback_code:
            payload["feedback_code"] = self.feedback_code
        return payload


def _integer(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value >= 0 else None


def parse_sandbox_result(payload: Any) -> SandboxResult:
    """Validate the runner payload before it reaches durable attempt storage."""

    if not isinstance(payload, dict):
        raise SandboxError(
            "quiz.sandbox_invalid_response",
            "The code sandbox returned an invalid response.",
        )
    status = payload.get("status")
    feedback = payload.get("feedback")
    feedback_code = payload.get("feedback_code", "")
    tests_passed = _integer(payload.get("tests_passed"))
    tests_failed = _integer(payload.get("tests_failed"))
    duration_ms = _integer(payload.get("duration_ms"))
    if (
        status not in SANDBOX_STATUSES
        or not isinstance(feedback, str)
        or not feedback.strip()
        or len(feedback) > SANDBOX_FEEDBACK_MAX
        or not isinstance(feedback_code, str)
        or len(feedback_code) > 64
        or tests_passed is None
        or tests_failed is None
        or duration_ms is None
    ):
        raise SandboxError(
            "quiz.sandbox_invalid_response",
            "The code sandbox returned an invalid response.",
        )
    return SandboxResult(
        status=cast(SandboxStatus, status),
        feedback=" ".join(feedback.split()),
        feedback_code=feedback_code,
        tests_passed=tests_passed,
        tests_failed=tests_failed,
        duration_ms=duration_ms,
    )


class SandboxClient:
    """Run registered exercises through the internal runner service."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.transport = transport

    async def run(self, *, exercise_id: str, code: str) -> SandboxResult:
        url = f"{self.settings.sandbox_url}/v1/run"
        payload = {"exercise_id": exercise_id, "code": code}
        try:
            async with httpx.AsyncClient(
                timeout=self.settings.sandbox_timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await client.post(url, json=payload)
        except httpx.TimeoutException as exc:
            raise SandboxError(
                "quiz.sandbox_timeout",
                "The code sandbox did not finish before the time limit. "
                "Simplify the solution and try again.",
            ) from exc
        except httpx.HTTPError as exc:
            raise SandboxError(
                "quiz.sandbox_unreachable",
                "The code sandbox is unreachable. Check the runner service, then try again.",
            ) from exc

        if response.status_code == 404:
            raise SandboxError(
                "quiz.exercise_unavailable",
                "This code exercise is no longer registered.",
                status_code=409,
            )
        if response.status_code == 422:
            raise SandboxError(
                "quiz.attempt_invalid_answer",
                "The sandbox rejected this submission.",
                status_code=422,
            )
        if response.status_code >= 400:
            raise SandboxError(
                "quiz.sandbox_unavailable",
                "The code sandbox is not available right now. Try again later.",
            )
        try:
            body = response.json()
        except ValueError as exc:
            raise SandboxError(
                "quiz.sandbox_invalid_response",
                "The code sandbox returned an invalid response.",
            ) from exc
        return parse_sandbox_result(body)


__all__ = [
    "SANDBOX_STATUSES",
    "SandboxClient",
    "SandboxError",
    "SandboxResult",
    "SandboxStatus",
    "parse_sandbox_result",
]
