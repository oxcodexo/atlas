# 07: Refresh and audit Wiki home, search, and creation dialogs

**What to build:** Apply the refreshed visual identity to the Wiki landing and
search-first home, search results and filters, lint panel, **New note** dialog,
and **Draft concept** dialog. Audit with the UI/accessibility guidelines and fix
all actionable layout, keyboard/focus, labels/ARIA, contrast, responsive, and
English/French issues. Preserve the existing search endpoint, grouped results,
filters and URL state, highlighted snippets, citation links, dialog workflows,
copy, and stable test IDs.

**Blocked by:** 05

**Status:** ready-for-agent

- [ ] Wiki home, search, lint panel, New note dialog, and Draft concept dialog
      use the refreshed tokens/primitives consistently and have no actionable
      audit findings in light/dark, English/French, desktop/mobile.
- [ ] Existing search behavior, filters/URL state, highlights, citation links,
      dialog flows, copy, and test IDs are preserved; relevant Playwright specs
      pass.
- [ ] Browser verification via Playwright CLI shows no overflow, clipping, or
      console errors at desktop and mobile widths.
- [ ] Frontend locale parity, TypeScript, and Vite production build pass.
