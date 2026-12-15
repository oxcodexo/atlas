# 05: Multiple-choice quizzes in ATLAS chat

**What to build:** The student asks ATLAS for a multiple-choice quiz in chat. ATLAS confirms the inferred setup, the course tutor generates and persists the whole quiz, ATLAS asks one question at a time without seeing answer keys, and the tutor grades once at the end. The student gets a full per-item review and can resume a persisted quiz after a timeout, reload, or new session.

**Blocked by:** 01 (ATLAS chat UI tool policy).

**Status:** ready-for-agent

- [ ] ATLAS infers the course, concepts, count, difficulty, and mode from the request, context, and mastery, then confirms the setup in one line before generating.
- [ ] ATLAS asks a clarifying question only when the course, concepts, or mode are genuinely ambiguous.
- [ ] The course tutor generates, validates, and persists the complete quiz before ATLAS asks the first question.
- [ ] ATLAS reads quizzes across courses through a student-safe view that omits every answer key while asking.
- [ ] Quiz generation and grading remain tutor-only, and no answer key reaches ATLAS or the student before submission.
- [ ] ATLAS asks one multiple-choice question at a time through the structured question tool with a timeout long enough for a study session.
- [ ] In-progress quiz state, including the current item and submitted answers, is durable enough that a question timeout, cancelled turn, reload, or new session can resume the same quiz without regrading.
- [ ] Attempts and mastery change only when the quiz is graded once at the end through the tutor's grading path.
- [ ] The final chat result shows score, correct/total, duration, submitted answer versus correct answer, rationale, citations, and mastery delta for every item.
- [ ] A new `quiz_attempts` MCP read tool exposes attempt history and detail to ATLAS across courses and to each tutor for its own course.
- [ ] ATLAS `quiz_get` access and `quiz_attempts` are covered by token scope, the scope guard, and gateway tool bundles; assessment reads cannot be borrowed across prefixes.
- [ ] Exam-critical quizzes stay `pending_review` until every item is approved; ATLAS does not ask their questions before approval and points the student to Approvals.
- [ ] Old attempts remain stored and are reachable through `quiz_attempts` after quiz pages are eventually removed.
- [ ] README and operations document the new quiz read tools and the student-safe quiz view.
- [ ] MCP contract, scope-guard, prompt, and gateway smoke coverage verify the safe view, one-question flow, resume, single final grading, history, exam-critical gate, and scope isolation.
