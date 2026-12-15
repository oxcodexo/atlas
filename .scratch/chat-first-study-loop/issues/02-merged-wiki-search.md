# 02: Merged Wiki search

**What to build:** Wiki becomes the only search surface. One query returns results grouped into Wiki pages and Source passages, preserves filters and URL state, and links every result back to the exact page or cited passage.

**Blocked by:** None (can start immediately).

**Status:** ready-for-agent

- [ ] Wiki has one search box with query, course, source kind, and format filters.
- [ ] Search state lives in the URL, so a copied or reloaded Wiki URL reproduces the same query and filters.
- [ ] Results are grouped into **Wiki pages** and **Source passages** with clear headings and distinct result cards.
- [ ] Source results keep source title, course, kind, format, sensitivity, page, filename, version, server-generated `<mark>` snippets, and citation links into the source viewer.
- [ ] Wiki results keep page title, course, path, type, status, origin, evidence count, highlighted snippets, and links to the Wiki page and evidence.
- [ ] Loading, empty, degraded-semantic-search, and error states are handled inside Wiki.
- [ ] The standalone Search navigation item and page are removed.
- [ ] The old search URL redirects to Wiki and preserves its query and filters.
- [ ] Existing Wiki browse, create note, manual concept drafting, page view, lint, approve, deprecate, revert, and proposal flows still work.
- [ ] Browser coverage verifies grouping, URL state, redirect behavior, highlighted snippets, and citation navigation.
