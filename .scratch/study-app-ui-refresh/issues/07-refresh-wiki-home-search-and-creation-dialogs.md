# 07: Refresh and audit Wiki home, search, and creation dialogs

**What to build:** Apply the refreshed visual identity to the Wiki landing and
search-first home, search results and filters, lint panel, **New note** dialog,
and **Draft concept** dialog. Audit with the UI/accessibility guidelines and fix
all actionable layout, keyboard/focus, labels/ARIA, contrast, responsive, and
English/French issues. Preserve the existing search endpoint, grouped results,
filters and URL state, highlighted snippets, citation links, dialog workflows,
copy, and stable test IDs.

**Blocked by:** 05

**Status:** done

- [x] Wiki home, search, lint panel, New note dialog, and Draft concept dialog
      use the refreshed tokens/primitives consistently and have no actionable
      audit findings in light/dark, English/French, desktop/mobile.
- [x] Existing search behavior, filters/URL state, highlights, citation links,
      dialog flows, copy, and test IDs are preserved; relevant Playwright specs
      pass.
- [x] Browser verification via Playwright CLI shows no overflow, clipping, or
      console errors at desktop and mobile widths.
- [x] Frontend locale parity, TypeScript, and Vite production build pass.

## Comments

- Implemented in `7d1ca09` (`Refresh Wiki home, search, and creation dialogs`).
- Refreshed the Wiki home header, search-first panel, result cards, filters,
  lint panel, New note dialog, and Draft concept dialog with the shared tokens,
  primitives, and typography utilities. Added `min-w-0` / overflow wrapping for
  long paths and identifiers, labeled the Wiki and lint regions, and moved the
  clear-filters action into the search header with a three-column desktop filter
  grid and focus restoration to the search input.
- Wired inline validation in both creation dialogs with `noValidate`, required
  fields, `aria-invalid` / `aria-describedby` error links, focus on the first
  invalid field, `dvh`-bounded scrollable dialogs, and focus restoration on
  cancel/Escape. Updated lint expand controls with `aria-expanded` /
  `aria-controls`, tone-colored left borders, and reduced-motion handling;
  preserved all dialog flows, copy, test IDs, grouped search results, URL state,
  highlighted snippets, and citation links.
- Added Playwright regression coverage in `wiki-home.spec.ts` and
  `wiki-search.spec.ts` for dialog validation/ARIA/focus, long-content
  containment in English/French at mobile and desktop widths, and clear-filters
  keyboard focus.
- Verification:
  - `npm --prefix frontend run build` — locale parity (857 keys), `tsc --noEmit`,
    and Vite production build passed.
  - Serialized Playwright run across `wiki-home`, `wiki-search`, `wiki-overflow`,
    and `design-system` specs — 14 passed, including mobile/desktop containment,
    dialog validation/focus, lint states, and token/font/focus checks.
  - Browser-checked through the worktree Vite server with Playwright CLI at
    1280x900 and 390x844 in light/dark and English/French across Wiki browse,
    search results/filters, lint findings, and both dialogs: no horizontal
    overflow (`scrollWidth <= clientWidth`), no clipped containers, visible
    focus/error states, and no runtime/page/console errors after sign-in.
    Temporary dev config, browser artifacts, and dev server were removed.
