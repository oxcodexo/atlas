# 05: Source metadata editing with guarded sensitivity sync

**What to build:** Make source metadata editable for active sources: title, kind, and sensitivity, through an Edit metadata dialog on cards and the viewer (course editing follows in ticket 06). Edits leave stored bytes, hash, format, and version untouched. Title and kind changes refresh the generated wiki source page in place. Sensitivity changes require a local-only warning confirmation and explicit API acknowledgement, then immediately apply the boundary: tightening to personal or restricted withdraws the generated page and removes embeddings, while loosening back to course republishes the page and queues embedding indexing. Trashed sources stay read-only, every successful change is audited, and validation errors are clear.

**Blocked by:** 03 — Source Trash and Restore lifecycle

**Status:** ready-for-agent

- [ ] An Edit metadata dialog on active source cards and the viewer edits title, kind, and sensitivity with validation; trashed sources remain read-only and the API rejects edits to them.
- [ ] Metadata edits do not modify stored bytes, SHA-256 hash, media format, or version number; title and kind changes refresh the generated wiki source page's title, frontmatter, evidence, and badges without changing page identity.
- [ ] Sensitivity changes require a confirmation explaining the local-only boundary and an explicit acknowledgement in the request; tightening to personal or restricted withdraws the generated wiki page and removes embeddings while keeping the source excluded from MCP/chat, and loosening to course republishes the page and queues embedding indexing.
- [ ] Validation rejects invalid fields; successful edits are audited with actor and before/after values; local study-app search behavior for personal and restricted sources and existing sensitivity tests remain intact.
- [ ] The dialog, guard flow, wiki and embedding synchronization, audit entries, English/French copy, and API contracts are covered by pytest and Playwright tests; docs and glossary are updated.
