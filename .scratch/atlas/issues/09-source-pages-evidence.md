# 09: Source pages and evidence

**What to build:** Every ingested course source gets a wiki source page that is automatically approved, with page-level evidence linking quotes back to the exact source page and bounding box. The student can open a source page, follow evidence into the viewer, and trust that the page is a near-verbatim extract rather than an AI summary.

**Blocked by:** 03 (ADA ingestion and page viewer), 08 (Wiki foundation).

**Status:** done

- [x] Each ingested course source gets one auto-approved source page with `origin: official` or `external` and `ai_generated: false`.
- [x] Evidence records source, page, quote, and bounding box, and resolves to a working viewer link.
- [x] The evidence API returns the evidence for a page and detects broken or missing references.
- [x] Source page creation is idempotent per source version; re-ingesting links the new version without invalidating old evidence.
- [x] Lint flags source pages with missing, broken, or uncited evidence.
- [x] Tests cover source-page generation, evidence resolution, re-ingest behavior, and lint.

## Comments

Implemented in `6affbda` (`feat(wiki): publish source pages with resolvable
evidence`). Review fixes landed in `51a64e9` (`fix(wiki): harden source page
publication and evidence`).

The generated page is keyed by `source_document_id`, so a new version reuses
the same wiki page id and Git history; citations held by other pages keep
resolving against the older source version. Course-sensitivity sources publish
to the wiki; `personal` and `restricted` sources stay out of the
agent-readable wiki. Startup backfills pages for sources that predate this
feature, and a wiki/Git failure leaves the converted source ready and
searchable for the next backfill.

Verification:

- `uv run pytest -q` — 149 passed, including source-page generation, evidence
  API resolution and broken references, same-version idempotency, new-version
  relinking, lint coverage, sensitivity exclusion, startup backfill, and
  publication-failure isolation.
- `uv run ruff check src tests` — passed.
- `uv run ruff format --check src tests` — passed.
- `uv run mypy src` — passed.
- `npm --prefix frontend run typecheck` — passed.
- `npm --prefix frontend run build` — passed with English and French catalogs
  in parity.
