# 21: Quiz/progress MCP and exam-critical review

**What to build:** Tutors can generate, fetch, and grade quizzes and read course mastery through MCP, while exam simulations and exam-critical items remain gated by human review. Scope rules keep one course's assessment data out of another course's agent.

**Blocked by:** 15 (MCP write surface), 18 (Quiz generation and validation), 19 (Quiz runner and deterministic grading), 20 (Mastery and progress dashboard).

**Status:** done

- [x] `quiz_generate`, `quiz_get`, `quiz_grade`, `progress_get`, and `mastery_get` are exposed with stable schemas.
- [x] A tutor token can generate and grade only for its own course; ATLAS can read all progress; cross-course access is forbidden.
- [x] Exam simulations and exam-critical quiz items require human review before they can be used.
- [x] An agent can generate a quiz, fetch it, grade an attempt, and read updated mastery through MCP.
- [x] `quiz_generate` accepts the request language or falls back to the account UI language through `user_profile`; quoted evidence stays in its original language.
- [x] Audit records the agent, course, quiz, and grading action.
- [x] Contract tests cover scope isolation, review gating, grading, progress, and error shapes.

## Comments

Implemented in `e2d14e0` with review fixes in `150fd04`.

Verification:
- `uv run pytest -q` — 315 passed against the real PostgreSQL testcontainer.
- `uv run ruff check src tests migrations` and `uv run ruff format --check src tests migrations` — pass.
- `uv run mypy src` — no issues in 50 source files.
- `node --test docker/openclaw/plugin-scope-guard/index.test.cjs` — 7 pass.

Review fixes: bound `quiz_get`, `progress_get`, `mastery_get`, and `review_status` to the caller's own gateway prefix (wiki and source reads stay cross-course), added ADR-0013 and updated the glossary/operations docs, revealed tutor-facing answer keys and rationales in `quiz_get`, extracted the shared quiz-load and account helpers, typed quiz ids as UUIDs, shared the quiz mode/difficulty literals with the HTTP API, and unified mastery band output through `ProgressService.bands()`.
