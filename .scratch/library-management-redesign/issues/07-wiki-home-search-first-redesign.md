# 07: Wiki home search-first redesign with create dialogs

**What to build:** Rebuild Wiki home on the new design system as a search-first page. A prominent search box drives the existing merged Wiki page / Source passage search with grouped results, filters, `<mark>` snippets, citation links, and URL state. **New note** and **Draft concept** become buttons that open dialogs instead of forms stacked on the page. The browse list remains below with tutor, type, and status filters stored in the URL, and lint is shown as a compact summary panel or banner with expandable details.

**Blocked by:** 01 — Design-system foundation, sidebar shell, and theme

**Status:** done

- [x] Wiki home leads with a prominent search box; search results remain grouped into Wiki pages and Source passages with `<mark>` snippets, citation links into the source viewer, and search/filter URL state preserved.
- [x] New note and Draft concept buttons open accessible dialogs with the existing create/draft behavior; the permanent inline create and draft forms are removed from the index.
- [x] Browse results are filterable by tutor, page type, and status with filters stored in the URL; loading, empty, and error states are restyled.
- [x] Lint is summarized in a compact panel or banner with expandable details preserving current lint information and actions.
- [x] All new copy has English/French parity, stable test IDs are provided, and API/Playwright tests cover search, create dialogs, browse filters, lint, and the preserved redirects/routes.

## Comments

- Implemented in `4ad8866` (`Redesign Wiki home around search and dialogs`) with code-review follow-ups in `77703ec` (`Address Wiki home review findings`).
- Wiki home now leads with the search card over the existing merged `/api/search` flow, keeping grouped Wiki pages / Source passages, `<mark>` snippets, citation links into the source viewer, and URL state for `q`, `course`, `kind`, and `format`. Filter updates read the live URL to avoid navigation races, and switching between search and browse drops filters that belong only to the other mode.
- `New note` and `Draft concept` are header buttons opening Radix dialogs on the shared UI primitives; their forms reset on open, guard double-submit, validate required fields, preserve create/draft payloads and navigation, and keep the saved-draft retry link. The permanent inline forms are removed from the index.
- Browse results use tutor, page type, and status filters in the URL (alongside search/browse mode cleanup), with restyled loading, error, and empty states including active-filter clearing. Lint renders as a compact summary panel (neutral while loading/failed, success when clean) with severity badges, expandable findings that preserve page links, messages, refresh action, and loading/error handling.
- English/French copy parity verified (782 keys). API coverage extends `tests/test_hybrid_search.py` for merged `/api/search` course/kind/format filters and `<mark>` snippets, and `tests/test_wiki.py` for combined browse filters. Playwright adds `e2e/wiki-home.spec.ts` (dialog accessibility/validation/payload/navigation, saved retryable draft link, lint collapse/expand/refresh/error states, browse loading/empty/error/clear states), updates `e2e/wiki.spec.ts` and `e2e/wiki-search.spec.ts` (mode filter URL cleanup), and relies on existing preserved-route coverage in `e2e/wiki-search.spec.ts` (`/search` → `/wiki`) and `e2e/system.spec.ts` (`/review`, `/quizzes/*`, `/progress/*`).
- Verified:
  - `uv run pytest -q` — 567 passed
  - `uv run ruff check src tests migrations` and `uv run ruff format --check src tests migrations`
  - `uv run mypy src` — 59 source files clean
  - `npm --prefix frontend run build` — locale parity (782 keys), typecheck, and Vite build clean
  - `cd frontend && npx playwright test` — 35 passed
