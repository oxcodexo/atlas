# 10: Legacy CSS removal and full redesign verification

**What to build:** Remove the leftover hand-written stylesheet and unused legacy styles once every page has moved to the new design system, and run the full end-to-end verification of the feature. Check responsive layout, keyboard focus, contrast in light and dark themes, English/French parity, and all preserved behaviors across the study app. Finalize documentation: ADR for the design system, ADR-0015 amendment for Trash replacing Archive, glossary terms, README, and operations docs.

**Blocked by:** 02 — Sources organization, unified Add sources dialog, and source viewer redesign; 03 — Source Trash and Restore lifecycle; 04 — Permanent source deletion with citation guard; 05 — Source metadata editing with guarded sensitivity sync; 06 — Course-change wiki page move and redirect aliases; 07 — Wiki home search-first redesign with create dialogs; 08 — Wiki page redesign and deletion with impact; 09 — Operations pages redesign

**Status:** ready-for-agent

- [ ] The legacy hand-written stylesheet and dead styles are removed; the production build, locale parity, TypeScript, ruff, and mypy checks pass.
- [ ] The complete pytest suite (including migrations, sources, batches, wiki, search, sensitivity, review, MCP, audit, and worker tests) and the complete Playwright suite pass.
- [ ] Manual/visual checks confirm every study-app page and state in light and dark themes at desktop and mobile widths, with readable contrast, visible focus, and keyboard-usable dialogs, tabs, menus, and switches.
- [ ] Documentation is complete: design-system ADR, ADR-0015 amendment, glossary terms (Trash, Delete permanently, Restore, Source metadata), README, and operations docs reflect the final lifecycle, routes, and UI.
- [ ] No out-of-scope behavior leaked in: no new MCP tools or scope-guard changes, no Wiki Trash/undo or batch source/wiki actions, no Empty Trash, and chat-first learning surfaces remain unchanged.
