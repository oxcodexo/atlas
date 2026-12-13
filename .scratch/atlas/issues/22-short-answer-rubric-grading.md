# 22: Short-answer rubric grading

**What to build:** The student can answer open questions in writing and receive rubric-based feedback with citations. Low-confidence grades go to human review instead of being presented as authoritative.

**Blocked by:** 04 (UI language and localized diagnostics), 11 (Review queue and approval), 19 (Quiz runner and deterministic grading), 20 (Mastery and progress dashboard).

**Status:** done

- [x] Short-answer items store a prompt, rubric, reference answer, concepts, and evidence.
- [x] A judge model scores the answer against the rubric and returns criterion-level feedback in the request language, falling back to the account UI language, with citations; quoted evidence stays in its original language.
- [x] High-confidence scores update mastery; low-confidence scores create a review item and do not silently update mastery.
- [x] The UI supports writing and reviewing a short answer and shows the rubric feedback.
- [x] Validation rejects items with a missing rubric or missing evidence.
- [x] Tests use a fake judge for high- and low-confidence paths and cover review routing.

## Comments

Implemented in `b0d4e68` (feat: add short-answer rubric grading with judge review).

Verification:

- `uv run pytest -q` — 322 passed.
- `uv run ruff check src tests migrations`, `uv run ruff format --check src tests migrations`, `uv run mypy src` — clean.
- `npm --prefix frontend run build` — locales (835 keys), `tsc --noEmit`, and Vite build succeeded.
- `cd frontend && npx playwright test quiz.spec.ts review.spec.ts` — 5 passed, including writing a short answer and approving a low-confidence grade.

Review follow-up in `a11f0c4` (fix: address short-answer grading review findings):

- Low-confidence grades on exam-critical quizzes now queue at the `exam-critical` review tier; added a regression test.
- Updated `GLOSSARY.md` for `short_answer_grade`, `Rubric`, `Judge`, and tiered review.
- Extracted shared rubric normalization and a shared `QuizRubricFeedback` component.

Verification after the follow-up: `uv run pytest -q` — 323 passed; `ruff check`, `ruff format --check`, `mypy` — clean; `npm --prefix frontend run build` — succeeded; short-answer Playwright specs — 2 passed.
