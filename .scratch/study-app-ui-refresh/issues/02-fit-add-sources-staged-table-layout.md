# 02: Fit all staged-file columns in the Add sources dialog

**What to build:** Make the **Review files before import** area in the **Add
sources** dialog show every column and metadata control at once on desktop
without horizontal scrolling. Let the title input flex and keep selects and the
remove action compact, truncate long filenames with a tooltip showing the full
name, and make remove icon-only with an accessible name and tooltip. On narrow
screens, render each staged file as a compact stacked card instead of a
horizontal-scrolling table. Preserve existing batch defaults, per-file
overrides, duplicate decisions, progress, retry flows, and stable test IDs.

**Blocked by:** 01

**Status:** done

- [x] On a desktop viewport, the staged review table and dialog show file,
      title, document type, course, sensitivity, and remove controls visibly
      with no horizontal overflow (`scrollWidth <= clientWidth`).
- [x] Long filenames truncate with a tooltip/title exposing the full name; the
      title input takes flexible space; selects stay compact; remove is
      icon-only with accessible name and tooltip.
- [x] On a mobile viewport, staged files render as stacked cards with every
      control reachable and no horizontal overflow.
- [x] Existing batch import behavior and test IDs are preserved, and new
      Playwright e2e assertions cover desktop fit and mobile stacked layout.
- [x] Frontend locale parity, TypeScript, and Vite production build pass.

## Comments

- Implemented in `5162b6a` (`Fit staged source review with responsive table and cards`).
- Widened the Add sources dialog, made the desktop staged table compact with a
  flexible title input and compact selects, truncated filenames with a tooltip,
  converted remove to an icon-only tooltip button with an accessible name, and
  added a media-query switch to stacked staged-file cards on narrow screens.
- Verification:
  - `npm --prefix frontend run build` — locale parity (856 keys), `tsc --noEmit`,
    and Vite production build pass after merging the latest integration branch.
  - `cd frontend && npx playwright test e2e/source-batch.spec.ts` — 4 passed
    (including desktop six-column fit and mobile stacked-card overflow checks).
