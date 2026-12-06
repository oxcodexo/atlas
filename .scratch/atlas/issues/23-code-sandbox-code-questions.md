# 23: Code sandbox and code questions

**What to build:** The student can answer code exercises in a sandbox that runs hidden tests without network or host access. Code questions become part of the quiz flow, with deterministic results and clear failure messages.

**Blocked by:** 19 (Quiz runner and deterministic grading), 21 (Quiz/progress MCP and exam-critical review).

**Status:** ready-for-agent

- [ ] A dedicated runner image runs registered Python/pytest exercises with no network, read-only root, tmpfs, non-root user, and CPU, memory, time, and process limits.
- [ ] Only registered exercises can run; arbitrary code, shell commands, and unregistered tests are rejected.
- [ ] The Docker socket is available only to the runner, never to the study service or gateway.
- [ ] A code question appears in the quiz flow, runs hidden tests, and returns pass/fail with feedback.
- [ ] Timeouts, test failures, and sandbox violations produce clear, non-leaking errors.
- [ ] Tests cover pass, fail, timeout, forbidden exercise, and attempted network access.
