# 06: Prose and code quiz modes in ATLAS chat

**What to build:** ATLAS supports the remaining quiz modes in the same chat loop: numeric and short-answer questions asked in prose, and code questions answered with fenced code. Code is graded by the course tutor through the study sandbox, never by the OpenClaw agent sandbox.

**Blocked by:** 05 (multiple-choice quizzes in ATLAS chat).

**Status:** ready-for-agent

- [ ] Numeric questions are asked in prose and accept a numeric answer with the stored tolerance applied during grading.
- [ ] Short-answer questions are asked in prose, accept a free-form answer, and grade through the tutor's existing rubric and judge path.
- [ ] Low-confidence short-answer grades remain provisional, enter Approvals, and do not update mastery until approved; ATLAS explains that state in chat.
- [ ] Code questions ask the student to paste a fenced code block in chat.
- [ ] ATLAS passes the code answer to the tutor's `quiz_grade` path, which runs the registered exercise through the study sandbox with hidden tests and records the attempt.
- [ ] The student sees sanitized code feedback, score, rationale, citations, and mastery delta without raw test output or hidden tests crossing the agent boundary.
- [ ] The practice `sandbox_run` tool remains a dry run and never creates an attempt or changes mastery.
- [ ] OpenClaw's agent sandbox is not used for grading, and the study sandbox remains the only code-exercise runner.
- [ ] Prose and code quizzes use the same persisted setup, resume, single-final-grading, per-item review, and scope rules as multiple-choice quizzes.
- [ ] Prompt, MCP contract, sandbox, and gateway smoke coverage verify numeric, short-answer, code pass/fail, timeout, violation, provisional grading, and no-attempt practice runs.
