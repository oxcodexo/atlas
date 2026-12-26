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

**Status:** ready-for-agent

- [ ] Locale parity check, TypeScript check, Vite production build, and the
      full Playwright e2e suite pass.
- [ ] Playwright CLI browser verification covers every Study app page/state in
      light/dark, English/French, desktop/mobile with no unresolved overflow,
      clipping, console errors, or accessibility blockers.
- [ ] The three requested fixes are confirmed in the browser: staged columns
      fit without scrolling, source/trash actions are icon-only with tooltips
      and accessible names, and Wiki pages have no horizontal page scroll.
- [ ] Residual issues found during verification are fixed and re-verified.
- [ ] Project skills and ignore rules are in place, ADR-0017 is amended, and
      no backend/API/schema/MCP/gateway files were changed.
