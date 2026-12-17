# 06: Prose and code quiz modes in ATLAS chat

**What to build:** ATLAS supports the remaining quiz modes in the same chat loop: numeric and short-answer questions asked in prose, and code questions answered with fenced code. Code is graded by the course tutor through the study sandbox, never by the OpenClaw agent sandbox.

**Blocked by:** 05 (multiple-choice quizzes in ATLAS chat).

**Status:** done

- [x] Numeric questions are asked in prose and accept a numeric answer with the stored tolerance applied during grading.
- [x] Short-answer questions are asked in prose, accept a free-form answer, and grade through the tutor's existing rubric and judge path.
- [x] Low-confidence short-answer grades remain provisional, enter Approvals, and do not update mastery until approved; ATLAS explains that state in chat.
- [x] Code questions ask the student to paste a fenced code block in chat.
- [x] ATLAS passes the code answer to the tutor's `quiz_grade` path, which runs the registered exercise through the study sandbox with hidden tests and records the attempt.
- [x] The student sees sanitized code feedback, score, rationale, citations, and mastery delta without raw test output or hidden tests crossing the agent boundary.
- [x] The practice `sandbox_run` tool remains a dry run and never creates an attempt or changes mastery.
- [x] OpenClaw's agent sandbox is not used for grading, and the study sandbox remains the only code-exercise runner.
- [x] Prose and code quizzes use the same persisted setup, resume, single-final-grading, per-item review, and scope rules as multiple-choice quizzes.
- [x] Prompt, MCP contract, sandbox, and gateway smoke coverage verify numeric, short-answer, code pass/fail, timeout, violation, provisional grading, and no-attempt practice runs.

## Comments

Implemented in `7ef8753` (`feat(quiz): support prose and code quiz modes in ATLAS chat`) with review fixes in `2b28e16` (`fix(quiz): tighten prose and code quiz review coverage`).

Verification:

- `.venv/bin/python -m pytest -q` — 485 passed.
- `.venv/bin/python -m pytest -q tests/test_openclaw_config.py tests/test_mcp_quiz_modes.py tests/test_mcp_sandbox.py tests/test_mcp_quiz_progress.py` — 85 passed after the review fixes.
- `.venv/bin/ruff check src tests migrations scripts` and `.venv/bin/ruff format --check src tests migrations scripts` — clean.
- `.venv/bin/mypy src` — 57 source files clean.
- `node --test docker/openclaw/plugin-scope-guard/index.test.cjs` — 8 passed.

The ATLAS and six tutor prompts now document all four quiz modes and the shared chat loop: numeric prose answers use the stored tolerance, short-answer prose answers use the rubric and judge path, low-confidence grades stay provisional in Approvals with mastery unchanged until approval, code answers arrive as fenced blocks and are stripped to raw code before the tutor grades them in the study sandbox with hidden tests and sanitized feedback, and practice `sandbox_run` stays a dry run with no attempt or mastery change. MCP contract tests cover numeric tolerance inside and outside the bound, high- and low-confidence short-answer grading, approval and rejection of provisional grades without premature mastery, code safe views and progress/resume without grading, deterministic code generation, sanitized pass/fail/timeout/violation attempts, cross-course scope rules for all modes, codd fail-closed code generation, and the updated tool descriptions. Sandbox tests pin that `sandbox_run` creates no `QuizAttempt` or `ConceptMastery` row and writes no grading audit row. The gateway smoke script exercises all modes through scoped MCP tokens, including the code pass/fail/timeout/violation sandbox scenarios and a dry-run practice run; the live short-answer check verifies the provisional approval branch whenever the judge returns low confidence, while the deterministic MCP tests pin both provisional outcomes. Code exercised through the smoke uses raw code after ATLAS strips the fence; prompt contract tests pin the fence-stripping instructions because the live gateway smoke drives MCP tools directly rather than a simulated interactive chat.

Code review fixes: removed the "review queue" synonym in tutor prompts in favor of the glossary's "Approvals", extracted the shared safe-view/save/resume smoke helper, expanded cross-course `quiz_grade` scope checks to numeric, short-answer, and code quizzes, and tightened fence-stripping prompt assertions. Code items intentionally keep `citations: []` because registered exercises have no wiki evidence citation; the report still includes the citations field alongside sanitized feedback, score, rationale, and mastery delta.
