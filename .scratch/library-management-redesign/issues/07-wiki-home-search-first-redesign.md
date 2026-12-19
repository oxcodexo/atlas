# 07: Wiki home search-first redesign with create dialogs

**What to build:** Rebuild Wiki home on the new design system as a search-first page. A prominent search box drives the existing merged Wiki page / Source passage search with grouped results, filters, `<mark>` snippets, citation links, and URL state. **New note** and **Draft concept** become buttons that open dialogs instead of forms stacked on the page. The browse list remains below with tutor, type, and status filters stored in the URL, and lint is shown as a compact summary panel or banner with expandable details.

**Blocked by:** 01 — Design-system foundation, sidebar shell, and theme

**Status:** ready-for-agent

- [ ] Wiki home leads with a prominent search box; search results remain grouped into Wiki pages and Source passages with `<mark>` snippets, citation links into the source viewer, and search/filter URL state preserved.
- [ ] New note and Draft concept buttons open accessible dialogs with the existing create/draft behavior; the permanent inline create and draft forms are removed from the index.
- [ ] Browse results are filterable by tutor, page type, and status with filters stored in the URL; loading, empty, and error states are restyled.
- [ ] Lint is summarized in a compact panel or banner with expandable details preserving current lint information and actions.
- [ ] All new copy has English/French parity, stable test IDs are provided, and API/Playwright tests cover search, create dialogs, browse filters, lint, and the preserved redirects/routes.
