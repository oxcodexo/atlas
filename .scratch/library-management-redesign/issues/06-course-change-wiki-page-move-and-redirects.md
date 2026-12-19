# 06: Course-change wiki page move and redirect aliases

**What to build:** Complete source metadata editing by allowing the course to change. Moving a source to another tutor moves its generated wiki source page into the new course namespace and updates evidence and grouping. Old wiki page IDs, paths, links, and `/wiki/:pageId` URLs keep resolving through aliases persisted in the page's Markdown frontmatter so the wiki index rebuild and restarts preserve them. Repeated moves keep earlier aliases, and the UI redirects old page URLs to the moved page. The change is audited with before/after values.

**Blocked by:** 05 — Source metadata editing with guarded sensitivity sync

**Status:** ready-for-agent

- [ ] Editing a source's course moves the source into the new tutor section and moves its generated wiki source page to the new tutor namespace while keeping the same page identity semantics across the move.
- [ ] Aliases for prior page IDs and paths are persisted in Markdown frontmatter, survive an index rebuild/restart, and are not overwritten by repeated moves (all earlier aliases remain resolvable).
- [ ] Wiki page lookup resolves alias IDs and paths; relative and wiki links targeting an old path resolve to the current page; the UI redirects an old `/wiki/:pageId` URL to the current page.
- [ ] Title, kind, and sensitivity synchronization and all metadata validation continue to work after a move; the move is audited with actor and before/after values.
- [ ] API tests cover course move, alias resolution across rebuilds, repeated moves, and link rewriting; Playwright covers editing the course and following an old wiki page link/URL to the moved page; English/French copy and docs/glossary are updated.
