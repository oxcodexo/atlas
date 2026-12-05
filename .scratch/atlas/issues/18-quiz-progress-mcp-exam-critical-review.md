# 18: Quiz/progress MCP and exam-critical review

**What to build:** Tutors can generate, fetch, and grade quizzes and read course mastery through MCP, while exam simulations and exam-critical items remain gated by human review. Scope rules keep one course's assessment data out of another course's agent.

**Blocked by:** 12 (MCP write surface), 15 (Quiz generation and validation), 16 (Quiz runner and deterministic grading), 17 (Mastery and progress dashboard).

**Status:** ready-for-agent

- [ ] `quiz_generate`, `quiz_get`, `quiz_grade`, `progress_get`, and `mastery_get` are exposed with stable schemas.
- [ ] A tutor token can generate and grade only for its own course; ATLAS can read all progress; cross-course access is forbidden.
- [ ] Exam simulations and exam-critical quiz items require human review before they can be used.
- [ ] An agent can generate a quiz, fetch it, grade an attempt, and read updated mastery through MCP.
- [ ] Audit records the agent, course, quiz, and grading action.
- [ ] Contract tests cover scope isolation, review gating, grading, progress, and error shapes.
