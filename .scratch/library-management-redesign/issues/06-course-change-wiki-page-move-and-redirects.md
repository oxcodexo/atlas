# 06: Course-change wiki page move and redirect aliases

**What to build:** Complete source metadata editing by allowing the course to change. Moving a source to another tutor moves its generated wiki source page into the new course namespace and updates evidence and grouping. Old wiki page IDs, paths, links, and `/wiki/:pageId` URLs keep resolving through aliases persisted in the page's Markdown frontmatter so the wiki index rebuild and restarts preserve them. Repeated moves keep earlier aliases, and the UI redirects old page URLs to the moved page. The change is audited with before/after values.

**Blocked by:** 05 — Source metadata editing with guarded sensitivity sync

**Status:** done

- [x] Editing a source's course moves the source into the new tutor section and moves its generated wiki source page to the new tutor namespace while keeping the same page identity semantics across the move.
- [x] Aliases for prior page IDs and paths are persisted in Markdown frontmatter, survive an index rebuild/restart, and are not overwritten by repeated moves (all earlier aliases remain resolvable).
- [x] Wiki page lookup resolves alias IDs and paths; relative and wiki links targeting an old path resolve to the current page; the UI redirects an old `/wiki/:pageId` URL to the current page.
- [x] Title, kind, and sensitivity synchronization and all metadata validation continue to work after a move; the move is audited with actor and before/after values.
- [x] API tests cover course move, alias resolution across rebuilds, repeated moves, and link rewriting; Playwright covers editing the course and following an old wiki page link/URL to the moved page; English/French copy and docs/glossary are updated.


## Comments

- Implemented in `aa04e3e` (`Move source wiki pages on course changes`) with code-review follow-ups in `85f3db6` (`Address course move review findings`).
- `PATCH /api/sources/{source_id}` now accepts `course`; edits update every version of the document's `course` without touching stored bytes, SHA-256 hash, media format, or version, and remain rejected for trashed sources with `409 source.trashed`. Validation uses explicit `source.invalid_course` for unsupported/missing course values, retains the other metadata validation/OpenAPI contracts, and audits `source.metadata_update` with actor, before/after values including course, and `changed_fields`.
- Course changes move the generated wiki source page to the new course namespace with a collision-safe slug that also avoids other pages' persisted aliases; the old Markdown path is removed and the move is committed with Git history (`--follow`). The page stays keyed by `source_document_id`, preserves created time/status/evidence, keeps prior IDs and paths in frontmatter `aliases` across repeated moves and moving back, excludes current ID/path from aliases, and remains refreshable by subsequent title/kind/sensitivity edits.
- Alias lookup is centralized for canonical/alias IDs and paths in repository find, `WikiService.get_page`, page link maps, index sync, and lint; `GET /api/wiki/pages/{id}` accepts alias IDs and the page endpoint accepts alias paths. Relative Markdown links and `[[wiki]]` links targeting old IDs/paths resolve to the moved page, lint treats them as valid incoming links to the canonical page, and the UI replaces old `/wiki/:pageId` URLs with the canonical page URL.
- Frontend `EditSourceMetadataDialog` includes the course selector, localized support note, and always sends the complete metadata payload so unchanged fields are no-ops. English/French copy and error messages were updated; `GLOSSARY.md`, `README.md`, `docs/operations.md`, and `docs/adr/0015-chat-first-study-loop.md` document course moves, aliases, lookup/redirect behavior, validation, and audit semantics.
- Tests: `tests/test_source_metadata.py` covers multi-version course moves and immutability, audit before/after, repeated moves and moving back, frontmatter alias persistence across `/api/wiki/reindex` and fresh-service restart sync/backfill, alias ID/path resolution over HTTP and service lookup, old ID/path link rewriting and lint, collision-safe slugs including alias shadowing, move-back canonical reclaim, and post-move title/kind/sensitivity validation and sync. `tests/test_wiki.py` covers frontmatter alias validation. `frontend/e2e/source-metadata.spec.ts` covers the course edit payload, group move, old `/wiki/:pageId` URL replacement redirect, old relative/wiki link resolution, and French course copy.
- Verified:
  - `uv run pytest -q` — 566 passed
  - `uv run ruff check src tests migrations` and `uv run ruff format --check src tests migrations`
  - `uv run mypy src` — 59 source files clean
  - `npm --prefix frontend run build` — locale parity (772 keys), typecheck, and Vite build clean
  - `cd frontend && npx playwright test` — 31 passed
