# 02: Merged Wiki search

**What to build:** Wiki becomes the only search surface. One query returns results grouped into Wiki pages and Source passages, preserves filters and URL state, and links every result back to the exact page or cited passage.

**Blocked by:** None (can start immediately).

**Status:** done

- [x] Wiki has one search box with query, course, source kind, and format filters.
- [x] Search state lives in the URL, so a copied or reloaded Wiki URL reproduces the same query and filters.
- [x] Results are grouped into **Wiki pages** and **Source passages** with clear headings and distinct result cards.
- [x] Source results keep source title, course, kind, format, sensitivity, page, filename, version, server-generated `<mark>` snippets, and citation links into the source viewer.
- [x] Wiki results keep page title, course, path, type, status, origin, evidence count, highlighted snippets, and links to the Wiki page and evidence.
- [x] Loading, empty, degraded-semantic-search, and error states are handled inside Wiki.
- [x] The standalone Search navigation item and page are removed.
- [x] The old search URL redirects to Wiki and preserves its query and filters.
- [x] Existing Wiki browse, create note, manual concept drafting, page view, lint, approve, deprecate, revert, and proposal flows still work.
- [x] Browser coverage verifies grouping, URL state, redirect behavior, highlighted snippets, and citation navigation.

## Comments

Implemented in `78052da` (`feat(wiki): merge source search into wiki`) with review fixes in `253bdf2` (`fix(wiki): preserve browse filters and URL state`).

Verification:

- `npm --prefix frontend run build` — locale parity (en/fr), `tsc --noEmit`, Vite production build.
- `make lint` — ruff check/format and frontend typecheck.
- `make typecheck` — mypy (57 source files) and frontend typecheck.
- `uv run pytest -q` — 453 passed.
- `cd frontend && npx playwright test` — 15 passed. New `wiki-search.spec.ts` covers merged grouping, degraded/empty/error states, `/search` → `/wiki` redirect with `q`/`course`/`kind`/`format`, reloadable URL state, server `<mark>` snippets, source citation navigation, and browse course/collection/status filters. `wiki.spec.ts` still covers create, edit, approve, proposal, and merged search flows.

Code review found one spec regression: browse type/status filters had been dropped. `253bdf2` restores them in browse mode, keeps the merged search filters in search mode, stores both sets in the URL, and adds browser coverage. Standards review findings about sharing URL filter keys and stale response state were also addressed; the optional card-shell/file-split refactors were left out to keep the merge focused.
