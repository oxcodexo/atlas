# 29: Sandbox-run MCP tool

**What to build:** A tutor token can run one registered code exercise through MCP and receive the same sanitized pass/fail result as the quiz flow, without exposing the Docker socket or hidden tests to the agent surface.

**Blocked by:** 15 (MCP write surface), 23 (Code sandbox and code questions).

**Status:** ready-for-agent

- [ ] `sandbox_run` is exposed with a stable schema for one registered exercise ID and a source submission.
- [ ] A tutor token can run only exercises in its own course; cross-course and unregistered IDs are forbidden.
- [ ] The tool returns only status, sanitized feedback, test counts, and duration; raw pytest output and hidden tests never cross MCP.
- [ ] Audit records the agent, course, and exercise ID.
- [ ] Contract tests cover scope isolation, success, failure, timeout, violation, and unregistered exercise errors.

## Comments

Spec source: `.scratch/atlas/spec.md` MCP table (`sandbox_run`, own course, Phase 5). Deferred from ticket 23 to keep that change scoped to the quiz flow.
