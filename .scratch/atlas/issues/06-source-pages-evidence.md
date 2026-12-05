# 06: Source pages and evidence

**What to build:** Every ingested course source gets a wiki source page that is automatically approved, with page-level evidence linking quotes back to the exact source page and bounding box. The student can open a source page, follow evidence into the viewer, and trust that the page is a near-verbatim extract rather than an AI summary.

**Blocked by:** 03 (ADA ingestion and page viewer), 05 (Wiki foundation).

**Status:** ready-for-agent

- [ ] Each ingested course source gets one auto-approved source page with `origin: official` or `external` and `ai_generated: false`.
- [ ] Evidence records source, page, quote, and bounding box, and resolves to a working viewer link.
- [ ] The evidence API returns the evidence for a page and detects broken or missing references.
- [ ] Source page creation is idempotent per source version; re-ingesting links the new version without invalidating old evidence.
- [ ] Lint flags source pages with missing, broken, or uncited evidence.
- [ ] Tests cover source-page generation, evidence resolution, re-ingest behavior, and lint.
