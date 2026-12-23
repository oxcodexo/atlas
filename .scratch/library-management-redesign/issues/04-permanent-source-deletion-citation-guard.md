# 04: Permanent source deletion with citation guard

**What to build:** Add permanent deletion to Trash. **Delete permanently** opens a consequences dialog naming everything removed, then purges the whole source document: every version, stored file blobs not referenced elsewhere, extracted pages, chunks, embeddings, batch links, and the generated wiki source page with a Git deletion commit. Permanent deletion is refused with a list of citing wiki pages when any other wiki page uses the source as evidence, and succeeds after those citations are removed. Historical quiz citations degrade gracefully as unavailable. The action is audited and available per item only.

**Blocked by:** 03 — Source Trash and Restore lifecycle

**Status:** done

- [x] Trash items offer Delete permanently with a consequences dialog naming the source, versions, stored file, extracted pages, embeddings, and generated wiki page; confirming performs the purge and prevents double submission.
- [x] Purge removes all versions, source pages, chunks, embeddings, and the generated wiki page (Markdown, index rows, and Git deletion commit), cancels outstanding jobs, clears nullable batch references, and deletes stored blobs only when no remaining source version or pending batch item references the same content.
- [x] Purge is blocked with a structured conflict listing citing wiki page titles and identifiers when any other wiki page's evidence references any version of the document; the document's own generated page is excluded; retry succeeds after citations are removed.
- [x] Historical quiz attempts and citations referencing a purged source remain stored and render unavailable citations without errors.
- [x] Purge is per item only (no Empty Trash), writes audit rows visible in System, and is covered by API/worker/storage-sharing, citation-blocking, and Playwright dialog and retry tests; docs and glossary reflect permanent deletion.

## Comments

- Implemented in `c10d4a5` (`Add permanent source deletion with citation guard`) with code-review follow-ups in `d39f1e4` (`Address permanent deletion review findings`).
- `POST /api/sources/{source_id}/purge` operates only on trashed documents (`source.not_trashed` otherwise), checks the wiki repository Markdown evidence directly so unindexed citation edits are seen, removes all versions and derived rows, cancels or fails outstanding jobs, deletes the generated wiki source page through a Git deletion commit, and deletes content-addressed blobs only when unreferenced by remaining versions or pending batch duplicates.
- Historical citation snapshots stay untouched in the database and degrade at read time through `CitationSnapshotResolver` for quiz attempts, review proposals, and review listings; trashed-but-not-purged sources remain resolvable.
- Wiki deletion is convergent on partial failure: Markdown/Git deletion commits before the purge transaction, while the DB mirror update stays in the caller's transaction so a retry reuses the existing deletion commit.
- Single `source.purge` audit row is written after blob outcomes are known; no new MCP tools, session and CSRF enforcement preserved.
- Verified:
  - `uv run pytest -q` — 536 passed
  - `uv run ruff check src tests migrations scripts` and `uv run ruff format --check src tests migrations scripts`
  - `uv run mypy src` — 59 source files clean
  - `npm --prefix frontend run check:locales` — en/fr match (755 keys)
  - `npm --prefix frontend run typecheck` and `npm --prefix frontend run build`
  - `cd frontend && npx playwright test` — 28 passed (including permanent deletion consequences/conflict/double-submit/retry coverage)
