# 04: Permanent source deletion with citation guard

**What to build:** Add permanent deletion to Trash. **Delete permanently** opens a consequences dialog naming everything removed, then purges the whole source document: every version, stored file blobs not referenced elsewhere, extracted pages, chunks, embeddings, batch links, and the generated wiki source page with a Git deletion commit. Permanent deletion is refused with a list of citing wiki pages when any other wiki page uses the source as evidence, and succeeds after those citations are removed. Historical quiz citations degrade gracefully as unavailable. The action is audited and available per item only.

**Blocked by:** 03 — Source Trash and Restore lifecycle

**Status:** ready-for-agent

- [ ] Trash items offer Delete permanently with a consequences dialog naming the source, versions, stored file, extracted pages, embeddings, and generated wiki page; confirming performs the purge and prevents double submission.
- [ ] Purge removes all versions, source pages, chunks, embeddings, and the generated wiki page (Markdown, index rows, and Git deletion commit), cancels outstanding jobs, clears nullable batch references, and deletes stored blobs only when no remaining source version or pending batch item references the same content.
- [ ] Purge is blocked with a structured conflict listing citing wiki page titles and identifiers when any other wiki page's evidence references any version of the document; the document's own generated page is excluded; retry succeeds after citations are removed.
- [ ] Historical quiz attempts and citations referencing a purged source remain stored and render unavailable citations without errors.
- [ ] Purge is per item only (no Empty Trash), writes audit rows visible in System, and is covered by API/worker/storage-sharing, citation-blocking, and Playwright dialog and retry tests; docs and glossary reflect permanent deletion.
