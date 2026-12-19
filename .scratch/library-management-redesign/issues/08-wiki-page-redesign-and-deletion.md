# 08: Wiki page redesign and deletion with impact

**What to build:** Redesign the Wiki page view on the new design system, including moved-page redirect handling from ticket 06, and add page deletion. Note, concept, synthesis, and report pages can be deleted after an accessible confirmation dialog lists incoming links and pending review items. Confirming removes the Markdown page and index data (links, evidence, embeddings, concepts), writes a Git commit with actor metadata, and withdraws pending review items. Incoming links elsewhere render as "page deleted". Auto-generated source pages expose no delete action and explain that they follow their source. Existing edit, propose, approve, deprecate, revert, evidence, and history flows keep working in the new design.

**Blocked by:** 01 — Design-system foundation, sidebar shell, and theme; 06 — Course-change wiki page move and redirect aliases

**Status:** ready-for-agent

- [ ] The Wiki page view is redesigned consistently with the new shell and components while preserving edit, propose, approve, deprecate, revert, evidence, and history flows and the old-URL redirect from course moves.
- [ ] A Delete action appears only for note, concept, synthesis, and report pages; source pages have no delete action and explain that they are managed through their source.
- [ ] Before deletion, an impact dialog lists incoming links and pending review items for the page; confirming deletes the Markdown page and index data, commits the deletion to Git with actor, and withdraws pending review items.
- [ ] Incoming links in other pages render as "page deleted"; Git history remains the only recovery path (no wiki trash or undo UI).
- [ ] Deletion is audited and visible in System; API/Playwright tests cover impact payload, source-page rejection, pending withdrawal, commit/history behavior, deleted-link rendering, and eligible-only delete actions; English/French copy and docs/glossary are updated.
