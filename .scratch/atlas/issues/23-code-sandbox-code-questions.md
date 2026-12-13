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
