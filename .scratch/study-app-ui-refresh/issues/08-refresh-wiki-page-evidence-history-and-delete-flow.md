# 08: Refresh and audit Wiki page view, evidence, history, and delete flow

**What to build:** Apply the refreshed visual identity to the Wiki page view:
header and actions, notices, edit and propose-change forms, Markdown reading
card, evidence section, history and revert flow, write-lint panel, and the Wiki
delete-impact dialog. Audit with the UI/accessibility guidelines and fix all
actionable layout, keyboard/focus, labels/ARIA, contrast, responsive, and
English/French issues while preserving the overflow containment and all
existing Wiki page workflows, copy, and stable test IDs.

**Blocked by:** 04, 05

**Status:** done

- [x] Wiki page view and its dialogs/forms/sections use the refreshed
      tokens/primitives consistently and have no actionable audit findings in
      light/dark, English/French, desktop/mobile.
- [x] Overflow containment remains effective: no page-level horizontal scroll
      for wide Markdown tables or long content, and no clipped content.
- [x] Existing edit, propose, approve, deprecate, revert, evidence, history,
      delete-impact, copy, and test-ID behavior is preserved; relevant
      Playwright specs pass.
- [x] Browser verification via Playwright CLI shows no overflow, clipping, or
      console errors at desktop and mobile widths.
- [x] Frontend locale parity, TypeScript, and Vite production build pass.

## Comments

Implemented in `85b70a8` (`Refresh wiki page view and dialogs`).

- Refreshed the Wiki page header/actions, info notices, edit and propose forms
  (focus on title, Escape/cancel restore focus, save/propose refocus and notices),
  Markdown reading card with focusable scrollable code/table regions, evidence
  and history regions, write-lint panel, revert confirmation dialog, and the
  delete-impact dialog using shared tokens, primitives, and locale keys.
- Preserved all existing Wiki page workflows, copy, locale parity, and stable
  test IDs; added red-first Playwright coverage in
  `frontend/e2e/wiki-page-audit.spec.ts`.
- Verified with `npm --prefix frontend run build` (locale parity: 861 keys,
  `tsc --noEmit`, Vite production build) and serialized Playwright (26 passed:
  `wiki-page-audit`, `wiki`, `wiki-overflow`, `wiki-home`, `wiki-search`,
  `review`, `source-metadata`, `design-system`).
- Browser-verified with Playwright CLI at 1280x900 and 390x844 in light/dark and
  English/French: real source page (tables, code, notices, evidence, history)
  plus edit/propose forms, revert dialog, long-content delete dialog, and
  write-lint after a mocked save. No page overflow or clipping outside intended
  table/code scroll containers, dialogs bounded and focus-restoring, and zero
  console errors.
