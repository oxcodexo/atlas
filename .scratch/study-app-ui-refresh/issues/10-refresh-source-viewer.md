# 10: Refresh and audit Source viewer

**What to build:** Apply the refreshed visual identity to the Source viewer:
header and source actions, page navigation, extracted page/Markdown rendering,
citation anchors and bounding-box highlights, technical details, read-only
In Trash state, and edit/reingest/trash controls. Audit with the
UI/accessibility guidelines and fix all actionable layout, keyboard/focus,
labels/ARIA, contrast, responsive, and English/French issues. Preserve existing
viewer behavior, citation deep links, copy, and stable test IDs.

**Blocked by:** 05

**Status:** done

- [x] Source viewer and its controls/states use the refreshed tokens/primitives
      consistently and have no actionable audit findings in light/dark,
      English/French, desktop/mobile.
- [x] Existing page navigation, citation anchors/highlights, reingest, edit,
      trash, and read-only In Trash behavior, copy, and test IDs are preserved;
      relevant Playwright specs pass.
- [x] Browser verification via Playwright CLI shows no overflow, clipping, or
      console errors at desktop and mobile widths.
- [x] Frontend locale parity, TypeScript, and Vite production build pass.

## Comments

- Implemented in `b47cc12` (`Refresh source viewer and audit accessibility`).
- Refreshed the viewer header, action bar, notices, ingestion job card,
  page navigator, reconstructed page preview, quote, extracted text, block
  list, and replace-file form using the ultramarine/saffron tokens, shared
  primitives, and typography utilities.
- Added a localized accessible name and pressed state to reconstructed block
  buttons, an accessible ingestion progressbar, a live copy-status
  announcement, accessible page/block navigation states, focus-visible rings
  and wrapping for extracted text, and responsive/error associations for the
  replace-file input.
- Extended `Notice` to accept block content and added `panelTitleClass`;
  hardened `TechnicalDetails` wrapping and focus visibility.
- Added `frontend/e2e/source-viewer.spec.ts` covering citation navigation and
  block selection, copy feedback, accessibility, progress/details behavior,
  read-only In Trash, and layout/no-overflow in light/dark, English/French,
  desktop/mobile.
- Verification:
  - `npm --prefix frontend run build` — locale parity (857 keys), `tsc --noEmit`,
    and Vite production build pass.
  - Serialized Playwright run across `design-system`, `sensitivity`,
    `source-actions`, `source-citation`, `source-format`, `source-metadata`,
    `source-viewer`, and `sources-organization` — 21 passed.
  - Playwright CLI verification against the Vite dev server and Compose
    backend in light/dark, English/French, at 1280x900 and 390x844 showed zero
    horizontal overflow, zero extracted-text overflow, no clipped controls,
    and no console or page errors; block selection updated URL/highlight and
    copy feedback worked.
