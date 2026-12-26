# 10: Legacy CSS removal and full redesign verification

**What to build:** Remove the leftover hand-written stylesheet and unused legacy styles once every page has moved to the new design system, and run the full end-to-end verification of the feature. Check responsive layout, keyboard focus, contrast in light and dark themes, English/French parity, and all preserved behaviors across the study app. Finalize documentation: ADR for the design system, ADR-0015 amendment for Trash replacing Archive, glossary terms, README, and operations docs.

**Blocked by:** 02 — Sources organization, unified Add sources dialog, and source viewer redesign; 03 — Source Trash and Restore lifecycle; 04 — Permanent source deletion with citation guard; 05 — Source metadata editing with guarded sensitivity sync; 06 — Course-change wiki page move and redirect aliases; 07 — Wiki home search-first redesign with create dialogs; 08 — Wiki page redesign and deletion with impact; 09 — Operations pages redesign

**Status:** done

- [x] The legacy hand-written stylesheet and dead styles are removed; the production build, locale parity, TypeScript, ruff, and mypy checks pass.
- [x] The complete pytest suite (including migrations, sources, batches, wiki, search, sensitivity, review, MCP, audit, and worker tests) and the complete Playwright suite pass.
- [x] Manual/visual checks confirm every study-app page and state in light and dark themes at desktop and mobile widths, with readable contrast, visible focus, and keyboard-usable dialogs, tabs, menus, and switches.
- [x] Documentation is complete: design-system ADR, ADR-0015 amendment, glossary terms (Trash, Delete permanently, Restore, Source metadata), README, and operations docs reflect the final lifecycle, routes, and UI.
- [x] No out-of-scope behavior leaked in: no new MCP tools or scope-guard changes, no Wiki Trash/undo or batch source/wiki actions, no Empty Trash, and chat-first learning surfaces remain unchanged.

## Comments

- Implemented in `dc656de` (`Remove legacy styles and complete study app verification`) with code-review follow-ups in `4172b5b` (`Address legacy CSS removal review findings`).
- Removed `frontend/src/legacy.css` and its import, migrated the loading screen and source viewer off legacy classes, removed the unused `--sidebar-primary` token, and moved viewer/test selectors to `aria-current` and semantic test IDs. Added Sources Active/Trash roving tab focus with Arrow/Home/End keys, visible focus treatment for dropdown menu items, and shared dialog/alert-dialog focus restoration via `use-restore-focus.ts`. Amended the feature spec's batch-completion wording to agree with the final UI behavior recorded in ticket 02 and the ADR/glossary/README/operations docs.
- Verification:
  - `uv run pytest -q` — 571 passed
  - `cd frontend && npx playwright test` — 40 passed (rerun after review fixes)
  - Visual/contrast/focus sweep across all study-app pages/states in light/dark themes at 1280×900 and 390×844 (118 captures) — 0 contrast, placeholder-contrast, horizontal-overflow, or focus failures; keyboard checks passed for dialog trap/Escape focus restore, Sources tabs, theme and account menus, Settings switch, Wiki lint disclosure, alert-dialog Escape restore, and mobile drawer trap/restore
  - `npm --prefix frontend run build` — locale parity (856 keys), `tsc --noEmit`, and Vite production build pass
  - `cd frontend && npx tsc --noEmit --noUnusedLocals --noUnusedParameters` — pass
  - `uv run ruff check src tests migrations scripts` and `uv run ruff format --check src tests migrations scripts` — pass
  - `uv run mypy src` — pass
  - `git diff --check` — pass
  - Out of scope confirmed untouched: no MCP tools or scope guards changed, no Wiki Trash/undo, no batch source/wiki actions, no Empty Trash, and chat-first surfaces unchanged.
