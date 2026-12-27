# 12: Final full-app visual, accessibility, and regression verification

**What to build:** Perform the final end-to-end verification of the refreshed
Study app on the integration branch. Run the frontend locale parity check,
TypeScript check, Vite production build, and full Playwright e2e suite. Use
Playwright CLI with Chromium against the running app to inspect every page in
light/dark themes, English/French, desktop and mobile viewports, capturing
screenshots/snapshots and checking console errors, horizontal overflow, clipped
text, tooltips, accessible names, and visible keyboard focus. Fix any residual
cross-app issues found, and confirm the installed skills, ignore rules, ADR
amendment, and regression tests are complete and consistent.

**Blocked by:** 02, 03, 04, 05, 06, 07, 08, 09, 10, 11

**Status:** done

- [x] Locale parity check, TypeScript check, Vite production build, and the
      full Playwright e2e suite pass.
- [x] Playwright CLI browser verification covers every Study app page/state in
      light/dark, English/French, desktop/mobile with no unresolved overflow,
      clipping, console errors, or accessibility blockers.
- [x] The three requested fixes are confirmed in the browser: staged columns
      fit without scrolling, source/trash actions are icon-only with tooltips
      and accessible names, and Wiki pages have no horizontal page scroll.
- [x] Residual issues found during verification are fixed and re-verified.
- [x] Project skills and ignore rules are in place, ADR-0017 is amended, and
      no backend/API/schema/MCP/gateway files were changed.

## Comments

- Verified at integration tip `0ee3c6d`; no residual code defects required
  changes during this verification pass, so only this ticket record is
  committed.
- `npm --prefix frontend run build` passed: locale parity (861 keys),
  `tsc --noEmit`, and Vite production build.
- Serialized full Playwright e2e suite passed: 68 tests passed in 3.5m
  (`flock /tmp/opencode/playwright-8010.lock ... npx playwright test`).
- Playwright CLI browser sweep (Chromium, real local backend) covered 8
  combinations: English/French, light/dark, desktop 1280x900 and mobile
  390x844. Covered Login, shell/nav/mobile drawer and account menu, Wiki home,
  search results/empty/filtered, lint expanded, create/draft dialogs, Wiki
  source/concept/AI-draft/editable pages with propose/edit/revert/delete-impact
  dialogs, Sources active/empty/trash, metadata/add-sources/purge dialogs,
  staged files, Source viewer citation/technical details/trash, System,
  Approvals pending/detail/reason validation/rubric feedback, Settings
  including validation error, moved notices/redirects, unknown-route redirect,
  and keyboard focus order. No document horizontal overflow
  (`scrollWidth <= clientWidth`), visible clipping, unnamed interactive
  controls, console errors, or page errors were found; all Tab stops showed
  visible focus indicators.
- Confirmed the three requested fixes in the browser across locales/themes:
  - Add Sources staged files fit at desktop without internal horizontal
    scrolling (0 controls outside the wrapper; `scrollWidth == clientWidth`)
    and render as cards on mobile with no overflow.
  - Source and Trash card actions are icon-only (`innerText === ''`) with SVG
    icons, localized accessible names, and tooltips on hover and keyboard
    focus for open/edit/reingest/trash and open/restore/purge.
  - Wiki source pages with wide Markdown tables have no page-level horizontal
    scroll at desktop (1280x900) or mobile (390x844); the table scrolls inside
    its bounded `wiki-table-scroll` region on mobile (`332` vs `314` px, page
    `scrollWidth == clientWidth`) and fits desktop (`908/908`). Evidence,
    history, and lint sections stay contained.
- Cleanup verification: restored the trashed source and deleted the temporary
  verification note through the UI; dev state returned to 13 active sources,
  0 trashed, 19 wiki pages, and 6 lint warnings. Temporary Vite config,
  screenshots, Playwright CLI artifacts, temp directory, and dev server were
  removed.
- Confirmed `.agents/skills/frontend-design`, `.agents/skills/playwright-cli`,
  `.agents/skills/web-design-guidelines`, `skills-lock.json`, and `.gitignore`
  ignore rules (`.playwright-cli/`, `.playwright/`) are present;
  `docs/adr/0017-design-system-shell-theme.md` contains the amendment; and
  regression specs cover shell/login, design system, sources, viewer,
  citations, review, system, runtime settings, and wiki flows. Integration
  branch product changes are limited to frontend/e2e/docs/skills (plus ticket
  records under `.scratch/`); no backend, API, schema, migration, MCP, gateway,
  or Python files were changed.

### Code-review follow-up

- Commit `6910768` fixes the code-review findings on
  `fix/study-app-ui-refresh-review`: select trigger/items use focus-visible
  border and ring tokens; a shared `BrandMark` with semantic ring tokens
  replaces the raw white palette rings (including the active sidebar ring);
  Add Sources uses the 1280px desktop table breakpoint with wrapping headers
  and an overflow guard; Settings uses ref-based field focus and drops the
  `beforeunload` guard; Approvals separates detail-load errors from action
  errors and shares one `review-action-error` notice; the Wiki revert flow is
  unchanged.
- `npm --prefix frontend run build` passed (locale parity 861 keys,
  `tsc --noEmit`, Vite production build).
- Full serialized Playwright e2e suite passed: 70/70 tests
  (`flock /tmp/opencode/playwright-8010.lock ... npx playwright test`). One
  earlier run hit a timing-sensitive dark-theme focus test; the spec passed on
  isolated rerun and a clean full rerun passed 70/70.
- Playwright CLI browser checks (Chromium, Vite dev server, real local
  backend) confirmed: French staged Add Sources at 1024x768 renders cards with
  no overflow and all controls inside their row/dialog bounds; French
  1280x900 table keeps all 6 columns and controls contained with no clipped
  cells; Settings validation focuses the threshold input, wires
  `aria-describedby`, and shows/clears the `ingestion-dirty` status; Approvals
  empty-reason actions show `review-action-error` and focus/link the reason
  textarea, while detail-load failures show `review-detail-error`; keyboard
  focus shows the semantic border/ring on the native select; `BrandMark`
  renders at the expected desktop/sidebar, tablet top-bar, and mobile drawer
  sizes with `ring-primary-foreground/15` and no `ring-white` classes.
- Restored the user language to English, signed out, stopped the Vite server,
  and removed temporary verification files. No backend/API/schema files were
  touched.
