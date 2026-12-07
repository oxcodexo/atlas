# 10: Embeddings and hybrid retrieval

**What to build:** Course chunks and approved wiki pages become semantically searchable alongside full-text search. Results are fused, trustworthy pages rank higher, and the system clearly falls back to full-text when embeddings are unavailable.

**Blocked by:** 02 (Model doctor), 07 (Chunking and full-text source search), 08 (Wiki foundation).

**Status:** done

- [x] Course chunks and approved wiki pages are embedded through 9Router; embeddings are cached by content hash and store model and dimension.
- [x] PostgreSQL full-text and pgvector cosine results are fused with reciprocal rank fusion.
- [x] Ranking boosts approved pages, official/external evidence, exam relevance, and recency; drafts remain visible but lower.
- [x] Search returns merged source and wiki results with status, evidence, and citation links.
- [x] An embedding failure degrades to full-text only and the response says it is degraded.
- [x] Changing the embedding model starts a re-embed job without breaking the current index.
- [x] `personal` and `restricted` content is excluded from embedding and search.
- [x] Tests cover fusion order, boosts, degraded mode, caching, and sensitivity filtering.

## Comments

Implemented in `2e06239` (feature) and `969fac6` (review fixes).

- Vectors are stored per model in `chunk_embeddings` and
  `wiki_page_embeddings`; `embedding_cache` is keyed by `(content_hash, model)`
  and records the dimension. A model change queues `embedding.reembed` and pins
  the new model only after the new index is complete.
- `GET /api/search` fuses full-text and vector ranks with RRF, then applies a
  relative trust/recency boost to the fused score. Source results now carry an
  evidence record as well as a citation link.
- Degraded responses set `degraded: true` and include a stable `degraded_error`
  with `code`, English fallback `message`, and `details`; the frontend
  translates known codes and falls back to the message.
- `personal` and `restricted` sources are excluded from shared search and
  embeddings here, as this ticket requires. Owner-local search for those
  sources remains with the later local-access ticket.
- Verification: `uv run pytest -q` (173 passed), `make lint`, `make typecheck`,
  and the Playwright `source-search` spec all pass.
