# 05: Multiple-choice quizzes in ATLAS chat

**What to build:** The student asks ATLAS for a multiple-choice quiz in chat. ATLAS confirms the inferred setup, the course tutor generates and persists the whole quiz, ATLAS asks one question at a time without seeing answer keys, and the tutor grades once at the end. The student gets a full per-item review and can resume a persisted quiz after a timeout, reload, or new session.

**Blocked by:** 01 (ATLAS chat UI tool policy).

**Status:** done

- [x] ATLAS infers the course, concepts, count, difficulty, and mode from the request, context, and mastery, then confirms the setup in one line before generating.
- [x] ATLAS asks a clarifying question only when the course, concepts, or mode are genuinely ambiguous.
- [x] The course tutor generates, validates, and persists the complete quiz before ATLAS asks the first question.
- [x] ATLAS reads quizzes across courses through a student-safe view that omits every answer key while asking.
- [x] Quiz generation and grading remain tutor-only, and no answer key reaches ATLAS or the student before submission.
- [x] ATLAS asks one multiple-choice question at a time through the structured question tool with a timeout long enough for a study session.
- [x] In-progress quiz state, including the current item and submitted answers, is durable enough that a question timeout, cancelled turn, reload, or new session can resume the same quiz without regrading.
- [x] Attempts and mastery change only when the quiz is graded once at the end through the tutor's grading path.
- [x] The final chat result shows score, correct/total, duration, submitted answer versus correct answer, rationale, citations, and mastery delta for every item.
- [x] A new `quiz_attempts` MCP read tool exposes attempt history and detail to ATLAS across courses and to each tutor for its own course.
- [x] ATLAS `quiz_get` access and `quiz_attempts` are covered by token scope, the scope guard, and gateway tool bundles; assessment reads cannot be borrowed across prefixes.
- [x] Exam-critical quizzes stay `pending_review` until every item is approved; ATLAS does not ask their questions before approval and points the student to Approvals.
- [x] Old attempts remain stored and are reachable through `quiz_attempts` after quiz pages are eventually removed.
- [x] README and operations document the new quiz read tools and the student-safe quiz view.
- [x] MCP contract, scope-guard, prompt, and gateway smoke coverage verify the safe view, one-question flow, resume, single final grading, history, exam-critical gate, and scope isolation.

## Comments

Implemented in `51e2ae0` (`feat(quiz): add durable multiple-choice quiz chat loop`) with review fixes in `d4d649f` (`fix(quiz): harden safe view, progress merge, and ATLAS-only save`).

Verification:

- `.venv/bin/python -m pytest -q` — 465 passed.
- `.venv/bin/python -m pytest -q tests/test_openclaw_config.py tests/test_mcp_quiz_progress.py` — 55 passed after the final formatting cleanup.
- `.venv/bin/ruff check src tests migrations scripts` and `.venv/bin/ruff format --check src tests migrations scripts` — clean.
- `.venv/bin/mypy src` — 57 source files clean.
- `node --test docker/openclaw/plugin-scope-guard/index.test.cjs` — 8 passed.

The quiz loop persists `Quiz`/`QuizItem` before asking and stores durable `QuizProgress`; ATLAS uses the student-safe view (withholding `answer_key` and `rationale`, keeping public `starter_code`), asks one multiple-choice question at a time through `ask_user`, saves merged progress with ATLAS-only `quiz_progress_save`, and resumes through `quiz_progress_get` without grading. The course tutor grades once with `quiz_grade`, which records the attempt and mastery deltas exactly once through `progress.record_attempt`; `quiz_attempts` exposes history/detail snapshots after quiz deletion. Unapproved and exam-critical quizzes return status metadata without items to ATLAS, and ATLAS `review_status`/`review_decide` redact `quiz_item` `answer_key`/`rationale` across `proposal`, `proposed`, and `diff`. Failed quiz safe views strip `error_detail.raw_attempts`. The gateway bundles, scope guard, and MCP handlers keep `review_decide` and `quiz_progress_save` ATLAS-only and assessment reads prefix-bound.
