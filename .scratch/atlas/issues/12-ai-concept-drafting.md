# 12: AI concept drafting from evidence

**What to build:** From approved source pages and their evidence, the system drafts a concept page in the request language, falling back to the user's UI language, with preserved source-language technical terms, citations, provenance, and draft status. The draft goes through review, and only approval makes it canonical.

**Blocked by:** 02 (Model doctor), 04 (UI language and localized diagnostics), 09 (Source pages and evidence), 10 (Embeddings and hybrid retrieval), 11 (Review queue and approval).

**Status:** done

- [x] The student can request a concept page for a topic and receive a draft in the request language, falling back to the account's UI language, with quoted evidence and technical terms preserved in their original language.
- [x] Every claim carries evidence; drafts with missing or invalid citations are rejected or flagged before entering review.
- [x] The draft is `ai_generated: true`, `status: draft`, and enters the appropriate normal or exam-critical review tier.
- [x] Approval commits the page and updates indexes; rejection keeps it out of canonical search and retrieval.
- [x] The page links its concepts and tags and appears in the course index.
- [x] A router failure preserves the draft state and reports a clear error.
- [x] Tests use a fake model and fixture evidence and prove that an uncited page cannot be approved.

## Comments

Implemented in `f11b77a` (feature) and `379a71c` (review fixes).

- `POST /api/wiki/concepts/draft` retrieves approved `source` pages matching the
  topic, resolves their evidence, and sends only clean evidence records to the
  model through a strict JSON schema. Each claim must cite at least one supplied
  `evidence_id`; uncited or invented citations return `422` before any page or
  review item is created.
- The rendering includes numbered claim citations plus a Sources section with
  the original quote, source title, page, and deep citation link. Evidence quotes
  and source-language terms are supplied verbatim and the model is instructed to
  keep them in their original language.
- Request language is detected from clear French/English signals, including
  accentless French words; ambiguous topics fall back to `users.language`.
  Failed router drafts keep the request language and show a localized
  placeholder, and failed drafts can be edited.
- Successful drafts are `ai_generated: true`, `status: draft`, update the course
  index, and enter normal or exam-critical review. Exam-critical retrieval only
  accepts official or external source kinds. AI-written concept, synthesis, and
  report pages require at least one clean evidence record to be approved, so an
  uncited or quote-mismatched page cannot become canonical.
- Router timeouts, unreachable routers, auth failures, and HTTP errors save a
  retryable draft and return a stable `drafting.*` code with the saved page ID;
  invalid model output is rejected without creating clutter. Approval commits the
  page and reindexes it; rejection leaves it as a draft outside canonical
  retrieval.
- The wiki index has a drafting panel with course, topic, language, and
  exam-critical controls, plus the saved-draft link after a router failure. En
  and fr catalogs cover the new UI and diagnostic codes.

Verification: `uv run pytest -q` (195 passed), `uv run ruff check src tests
migrations`, `uv run ruff format --check src tests migrations`, `uv run mypy
src/atlas`, and `npm --prefix frontend run build` (locales, `tsc`, Vite).
