# 29: Sandbox-run MCP tool

**What to build:** A tutor token can run one registered code exercise through MCP and receive the same sanitized pass/fail result as the quiz flow, without exposing the Docker socket or hidden tests to the agent surface.

**Blocked by:** 15 (MCP write surface), 23 (Code sandbox and code questions).

**Status:** done

- [x] `sandbox_run` is exposed with a stable schema for one registered exercise ID and a source submission.
- [x] A tutor token can run only exercises in its own course; cross-course and unregistered IDs are forbidden.
- [x] The tool returns only status, sanitized feedback, test counts, and duration; raw pytest output and hidden tests never cross MCP.
- [x] Audit records the agent, course, and exercise ID.
- [x] Contract tests cover scope isolation, success, failure, timeout, violation, and unregistered exercise errors.

## Comments

Spec source: `.scratch/atlas/spec.md` MCP table (`sandbox_run`, own course, Phase 5). Deferred from ticket 23 to keep that change scoped to the quiz flow.

- `cf12779` feat(mcp): add scoped sandbox run tool
- `6008b05` fix(mcp): record target course and complete sandbox docs

Verification:

- `uv run pytest -q` — 446 passed (includes `tests/test_mcp_sandbox.py` contract tests for success/audit, failure, timeout, violation, cross-course, ATLAS, unregistered study/runner IDs, invalid and oversized input, malformed ID, and unavailable runner).
- `node --test docker/openclaw/plugin-scope-guard/index.test.cjs` — 7 passed.
- `uv run ruff check src tests` and `uv run ruff format --check src tests` — clean.
- `uv run mypy src` — clean.
- Code review (Standards + Spec) fixes: deny-path audit records the target exercise's course, tutor prompts list `sandbox_run`, and README/operations/ADR-0013/ADR-0014 document the tool and write-guard list.
