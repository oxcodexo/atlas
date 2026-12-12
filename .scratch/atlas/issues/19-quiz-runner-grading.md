# 19: Quiz runner and deterministic grading

**What to build:** The student can take a generated quiz in the study app, submit answers, and receive a deterministic score with feedback and citations. Every attempt is stored with the evidence needed for mastery.

**Blocked by:** 18 (Quiz generation and validation).

**Status:** done

- [x] A quiz can be started from the study app and shows questions one at a time or as a list.
- [x] Multiple-choice and numeric answers are graded deterministically with no model call.
- [x] Feedback shows correct or incorrect, the rationale, and the supporting citation.
- [x] Attempts store answers, score, duration, item IDs, and concept IDs; multiple attempts are timestamped.
- [x] The AI-generated badge and quiz provenance remain visible while taking the quiz.
- [x] Tests cover correct, incorrect, partial numeric, and invalid submissions, plus attempt persistence.

## Comments

Implemented in `f29d800` with review fixes in `fb61d22` and `a71b630`.

Verification:
- `uv run pytest -q` — 298 passed against the real PostgreSQL testcontainer.
- `npm --prefix frontend run build` — locale catalogs match (731 keys), TypeScript passes, Vite build succeeds.
- `npm --prefix frontend run e2e` — 10 Playwright tests passed, including a five-question quiz run with deterministic feedback, a citation, provenance/AI badge while answering, and attempt history.
- `uv run ruff check src tests migrations`, `uv run ruff format --check src tests migrations`, `uv run mypy src` — clean.

Review notes: the HTTP + PostgreSQL suite covers real grading and persistence; the browser smoke mocks quiz routes to exercise the runner UI. A grouped attempt stores per-item answers and a single duration, and commas are always decimal separators (`3,14` → 3.14; thousands separators are unsupported).
