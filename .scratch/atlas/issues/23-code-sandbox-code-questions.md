# 23: Code sandbox and code questions

**What to build:** The student can answer code exercises in a sandbox that runs hidden tests without network or host access. Code questions become part of the quiz flow, with deterministic results and clear failure messages.

**Blocked by:** 19 (Quiz runner and deterministic grading), 21 (Quiz/progress MCP and exam-critical review).

**Status:** done

- [x] A dedicated runner image runs registered Python/pytest exercises with no network, read-only root, tmpfs, non-root user, and CPU, memory, time, and process limits.
- [x] Only registered exercises can run; arbitrary code, shell commands, and unregistered tests are rejected.
- [x] The Docker socket is available only to the runner, never to the study service or gateway.
- [x] A code question appears in the quiz flow, runs hidden tests, and returns pass/fail with feedback.
- [x] Timeouts, test failures, and sandbox violations produce clear, non-leaking errors.
- [x] Tests cover pass, fail, timeout, forbidden exercise, and attempted network access.

## Comments

Implemented in `5111451` (feat: add isolated code sandbox and code quiz exercises)
and `d65c37f` (docs: number the sandbox ADR and document sandbox env vars).

Verification:

- `uv run pytest -q` — 352 passed (includes `test_code_quizzes.py`,
  `test_sandbox_runner.py`, `test_sandbox_isolation.py`).
- `uv run ruff check src tests migrations scripts`,
  `uv run ruff format --check src tests migrations scripts`,
  `uv run mypy src` — clean.
- `npm --prefix frontend run build` — locales (852 keys), `tsc --noEmit`,
  Vite build.
- `npm --prefix frontend run e2e` — 14 Playwright tests passed, including the
  code-editor sandbox-feedback flow.
- Real Docker smoke against `atlas-sandbox:0.1.0` returned pass, test-failure,
  syntax-error, network-violation, process-violation, and timeout responses;
  the smoke container was removed afterward.

Review follow-up in `4e7235f` (fix: address code sandbox review findings):
added French rationales and localized sandbox feedback codes, fixed the
`os._exit(0)` grading bypass, introduced
`quiz.attempt_unusable_code_answer_key`, advertised only concepts covered by
the selected exercises, bounded the runner service itself with CPU, memory, and
PID limits, corrected the dev docs, renumbered the ADR, and recorded the deferred
MCP `sandbox_run` tool as ticket 29. `54e5fb5` tightened the exit-zero check
so a run that reports fewer passing tests than the exercise contains is an
error, not a pass.

Verification after the review fixes:

- `uv run pytest -q` — 356 passed.
- `uv run ruff check src tests migrations scripts`,
  `uv run ruff format --check src tests migrations scripts`,
  `uv run mypy src` — clean.
- `npm --prefix frontend run build` — locales (864 keys), `tsc --noEmit`,
  Vite build.
- `npm --prefix frontend run e2e` — 14 passed.
- `docker compose config --quiet` — valid.
- Real runner smoke confirmed `feedback_code` on pass/fail/network/timeout and
  returned `error`/`tests_not_run` for an `os._exit(0)` solution.
