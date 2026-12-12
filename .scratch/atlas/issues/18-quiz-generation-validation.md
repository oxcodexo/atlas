# 18: Quiz generation and validation

**What to build:** The student can generate a practice quiz from approved course knowledge. Items are grounded in evidence, validated before use, and clearly marked as AI-generated; broken or uncited items never reach the quiz runner.

**Blocked by:** 04 (UI language and localized diagnostics), 10 (Embeddings and hybrid retrieval), 11 (Review queue and approval).

**Status:** done

- [x] The student can request a multiple-choice or numeric quiz for a course and concept set.
- [x] Generation uses approved wiki pages and evidence and returns prompt, choices, answer key, rationale, difficulty, concept IDs, and citations.
- [x] Generated items use the request language, falling back to the account's UI language; quoted evidence and technical terms keep their original language.
- [x] Validation rejects invalid schema, inconsistent answer keys, missing citations, duplicate stems, and uncovered concepts; retries at most twice.
- [x] Valid practice items auto-approve with an AI-generated badge; exam-critical items go to human review.
- [x] The quiz list and detail views show provenance, citations, difficulty, and status.
- [x] A router or validation failure preserves the draft and reports a clear error.
- [x] Tests use a fake model and cover valid, invalid, duplicate, uncited, and retry-exhausted cases.

## Comments

Implemented in `bbf0cb5` (feature) and `2327819` (review fixes).

- `POST /api/quizzes/generate` builds multiple-choice or numeric quizzes from
  approved wiki pages and resolved evidence. Items carry prompt, choices, answer
  key, rationale, difficulty, concept IDs, and full citations; the raw model
  attempts are preserved on validation or router failure.
- Validation enforces the strict item schema, answer-key consistency, finite
  numeric tolerance, citations inside the supplied evidence set, duplicate
  stems, concept coverage, and requested-language output. Invalid output is
  retried at most twice (three total attempts), with an optional explicit
  language else the account UI language.
- Practice items auto-approve with `ai_generated: true`; exam-critical items
  require official/external evidence, enter `pending_review`, and are submitted
  as `quiz_item` review items. Approving every item unlocks the quiz; rejecting
  one marks it failed and unusable.
- `/api/quizzes` and `/api/quizzes/{id}` expose list/detail provenance,
  citations, difficulty, status, and saved failure details. The study UI adds
  the generation form, filters, list, and detail views.
- Tests use the fake upstream and cover valid MCQ/numeric quizzes, language
  fallback and mismatch, invalid schema, inconsistent answer keys, duplicates,
  uncited items, uncovered concepts, missing tolerance, retry exhaustion,
  router failure preservation, origin provenance, and exam-critical approval and
  rejection.

Verification:

- `uv run pytest -q` — 285 passed.
- `uv run pytest tests/test_quizzes.py tests/test_review.py -q` — 30 passed.
- `uv run ruff check src tests migrations` — passed.
- `uv run ruff format --check src tests migrations` — passed.
- `uv run mypy src` — passed.
- `npm --prefix frontend run build` — passed (699 locale keys).
