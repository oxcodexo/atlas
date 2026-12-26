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

**Status:** ready-for-agent

- [ ] On a desktop viewport, the staged review table and dialog show file,
      title, document type, course, sensitivity, and remove controls visibly
      with no horizontal overflow (`scrollWidth <= clientWidth`).
- [ ] Long filenames truncate with a tooltip/title exposing the full name; the
      title input takes flexible space; selects stay compact; remove is
      icon-only with accessible name and tooltip.
- [ ] On a mobile viewport, staged files render as stacked cards with every
      control reachable and no horizontal overflow.
- [ ] Existing batch import behavior and test IDs are preserved, and new
      Playwright e2e assertions cover desktop fit and mobile stacked layout.
- [ ] Frontend locale parity, TypeScript, and Vite production build pass.
