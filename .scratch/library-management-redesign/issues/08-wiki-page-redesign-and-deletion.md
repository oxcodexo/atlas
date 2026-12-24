# 08: Wiki page redesign and deletion with impact

**What to build:** Redesign the Wiki page view on the new design system, including moved-page redirect handling from ticket 06, and add page deletion. Note, concept, synthesis, and report pages can be deleted after an accessible confirmation dialog lists incoming links and pending review items. Confirming removes the Markdown page and index data (links, evidence, embeddings, concepts), writes a Git commit with actor metadata, and withdraws pending review items. Incoming links elsewhere render as "page deleted". Auto-generated source pages expose no delete action and explain that they follow their source. Existing edit, propose, approve, deprecate, revert, evidence, and history flows keep working in the new design.

**Blocked by:** 01 — Design-system foundation, sidebar shell, and theme; 06 — Course-change wiki page move and redirect aliases

**Status:** done

- [x] The Wiki page view is redesigned consistently with the new shell and components while preserving edit, propose, approve, deprecate, revert, evidence, and history flows and the old-URL redirect from course moves.
- [x] A Delete action appears only for note, concept, synthesis, and report pages; source pages have no delete action and explain that they are managed through their source.
- [x] Before deletion, an impact dialog lists incoming links and pending review items for the page; confirming deletes the Markdown page and index data, commits the deletion to Git with actor, and withdraws pending review items.
- [x] Incoming links in other pages render as "page deleted"; Git history remains the only recovery path (no wiki trash or undo UI).
- [x] Deletion is audited and visible in System; API/Playwright tests cover impact payload, source-page rejection, pending withdrawal, commit/history behavior, deleted-link rendering, and eligible-only delete actions; English/French copy and docs/glossary are updated.

## Comments

- Implemented in `e9e2666` (`Redesign Wiki page view and add deletion with impact`) with code-review follow-ups in `478f3ac` (`Address wiki deletion review findings`).
- Deletion is an operation rather than a fifth page status: the Markdown file and indexed rows (links, evidence, embeddings, concepts) are removed, eligible page aliases and paths are checked for pending review items and those items are withdrawn, and one Git deletion commit plus a `wiki.page.delete` audit row are written. The response omits `status` instead of fabricating `deleted`; the backend allowlist and frontend action eligibility both admit only `note`, `concept`, `synthesis`, and `report`.
- Deleted-link rendering uses an explicit backend `deleted_links` list derived from prior Git deletion commits (including aliases and paths), not from missing index entries or a `.md` suffix. Raw `/wiki/:id` links resolve through the same link map, links to never-created pages remain distinct, and external URLs such as `https://.../guide.md` are not marked deleted.
- Review fixes also shared the `ReviewStatus` literal (including `withdrawn`) across review API/MCP surfaces, included page paths when matching pending reviews for withdrawal, extracted the deletion service helper without changing stale-mirror recovery, migrated Wiki Markdown typography to Tailwind classes, and removed the dead `.wiki-markdown` rules from `legacy.css`. Regression coverage now exercises path-targeted reviews, raw `/wiki/` links, external `.md` URLs, and missing `.md` links.
- Verification:
  - `uv run pytest -q --disable-warnings --tb=short` — 571 passed
  - `uv run ruff check src tests migrations scripts` and `uv run ruff format --check src tests migrations scripts` — pass
  - `uv run mypy src` — 59 source files clean
  - `npm --prefix frontend run build` — locale parity (806 keys), `tsc --noEmit`, and Vite production build pass
  - `npm --prefix frontend run e2e` — 37 passed
