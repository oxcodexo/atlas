# 09: Refresh and audit Sources library and dialogs

**What to build:** Apply the refreshed visual identity to the Sources library
page: toolbar and filters, tutor sections, active Source cards, Trash cards,
**Add sources** dialog, **Edit metadata** dialog, and purge consequences dialog.
Audit with the UI/accessibility guidelines and fix all actionable layout,
keyboard/focus, labels/ARIA, contrast, responsive, and English/French issues.
Preserve the staged-table layout fix, icon-only actions, icon tooltips, batch
flows, source lifecycle flows, copy, and stable test IDs.

**Blocked by:** 02, 03, 05

**Status:** done

- [x] Sources library, cards, Trash view, and all Sources dialogs use the
      refreshed tokens/primitives consistently and have no actionable audit
      findings in light/dark, English/French, desktop/mobile.
- [x] The staged-table desktop fit and mobile stacked layout remain intact;
      all staged columns stay visible without horizontal scroll.
- [x] Source and Trash actions remain icon-only with accessible names and
      tooltips; existing test IDs, batch flows, metadata editing, trash/restore,
      and purge flows are preserved; relevant Playwright specs pass.
- [x] Browser verification via Playwright CLI shows no overflow, clipping, or
      console errors at desktop and mobile widths.
- [x] Frontend locale parity, TypeScript, and Vite production build pass.

## Comments

- Implemented in `a68bb49` (`Refresh sources library, cards, and dialogs`) and
  `ff798b8` (`Restore dialog focus when inputs autofocus`).
- Refreshed the Sources header, filters, tabs/panels, tutor sections, active and
  Trash cards, long-content wrapping, and the Add sources / Edit metadata /
  purge dialogs using the shared tokens, primitives, and typography utilities.
- Added `role="tabpanel"` / `aria-controls` wiring, labeled dialogs, icon-button
  tooltips and destructive hover treatment, and focused/ARIA error states.
- Fixed shared dialog focus restoration (`use-restore-focus.ts`) so dialogs
  whose inputs use `autoFocus` still restore focus to the invoking control.
- Verification:
  - `npm --prefix frontend run build` — locale parity (857 keys), `tsc --noEmit`,
    and Vite production build pass after merging the latest integration branch.
  - Serialized Playwright run across `sensitivity`, `source-actions`,
    `source-batch`, `source-format`, `source-metadata`, and
    `sources-organization` — 17 passed, including desktop staged-table fit,
    mobile stacked cards, icon-only tooltips, long-content overflow, and focus
    restoration.
  - Final Playwright CLI sweep in ticket 12 covers these screens in light/dark,
    English/French, desktop/mobile.
