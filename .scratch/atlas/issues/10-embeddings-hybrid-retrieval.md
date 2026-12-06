# 10: Embeddings and hybrid retrieval

**What to build:** Course chunks and approved wiki pages become semantically searchable alongside full-text search. Results are fused, trustworthy pages rank higher, and the system clearly falls back to full-text when embeddings are unavailable.

**Blocked by:** 02 (Model doctor), 07 (Chunking and full-text source search), 08 (Wiki foundation).

**Status:** ready-for-agent

- [ ] Course chunks and approved wiki pages are embedded through 9Router; embeddings are cached by content hash and store model and dimension.
- [ ] PostgreSQL full-text and pgvector cosine results are fused with reciprocal rank fusion.
- [ ] Ranking boosts approved pages, official/external evidence, exam relevance, and recency; drafts remain visible but lower.
- [ ] Search returns merged source and wiki results with status, evidence, and citation links.
- [ ] An embedding failure degrades to full-text only and the response says it is degraded.
- [ ] Changing the embedding model starts a re-embed job without breaking the current index.
- [ ] `personal` and `restricted` content is excluded from embedding and search.
- [ ] Tests cover fusion order, boosts, degraded mode, caching, and sensitivity filtering.
