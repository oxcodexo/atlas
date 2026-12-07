# 07: Chunking and full-text source search

**What to build:** Ingested ADA pages become searchable in French and English. The student can search a term, filter by course, pedagogical kind, or source format, and open a ranked result at the cited page and bounding box, before embeddings are introduced.

**Blocked by:** 03 (ADA ingestion and page viewer), 06 (Source format visibility).

**Status:** done

- [x] Pages are chunked to roughly 800 tokens with about 100 tokens of overlap, retaining source, page, and bounding box.
- [x] French and English full-text indexes are populated for every chunk; search returns ranked chunks with snippets.
- [x] The search UI supports query, course, kind, and format filters; each result opens the source viewer at the correct page and bounding box.
- [x] Search results expose the derived source format, and the format filter uses the same derivation as the Sources page.
- [x] Empty, very short, and failed pages do not produce empty or duplicate chunks.
- [x] Search results expose source, page, and a stable citation anchor.
- [x] Tests cover French and English terms, filters, short pages, and citation resolution.

## Comments

- Implemented in `f123978`; review fixes in `e923daf`.
- Verified with `uv run pytest -q` (128 passed), `make lint`, `make typecheck`, `npm --prefix frontend run build`, and `cd frontend && npx playwright test` (5 passed).
- `0005_chunks_search` creates the `chunks` table with generated French and English `tsvector` columns, GIN indexes, cascade deletes, and a backfill for pages ingested before the migration.
- `tests/test_chunking.py` covers overlap, deduplication, short/empty/failed pages, and bbox retention. `tests/test_search.py` covers French and English terms, combined filters, archived/superseded visibility, citation anchors, and reingest idempotence. `tests/test_migrations.py` verifies the backfill. `frontend/e2e/source-search.spec.ts` covers the search filters and viewer deep link.
- Full-text search is the retrieval mode for this ticket; embeddings, hybrid ranking, and degraded-mode signalling remain in ticket 10.

