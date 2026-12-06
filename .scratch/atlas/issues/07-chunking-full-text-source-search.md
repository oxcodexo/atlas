# 07: Chunking and full-text source search

**What to build:** Ingested ADA pages become searchable in French and English. The student can search a term, filter by course, pedagogical kind, or source format, and open a ranked result at the cited page and bounding box, before embeddings are introduced.

**Blocked by:** 03 (ADA ingestion and page viewer), 06 (Source format visibility).

**Status:** ready-for-agent

- [ ] Pages are chunked to roughly 800 tokens with about 100 tokens of overlap, retaining source, page, and bounding box.
- [ ] French and English full-text indexes are populated for every chunk; search returns ranked chunks with snippets.
- [ ] The search UI supports query, course, kind, and format filters; each result opens the source viewer at the correct page and bounding box.
- [ ] Search results expose the derived source format, and the format filter uses the same derivation as the Sources page.
- [ ] Empty, very short, and failed pages do not produce empty or duplicate chunks.
- [ ] Search results expose source, page, and a stable citation anchor.
- [ ] Tests cover French and English terms, filters, short pages, and citation resolution.
