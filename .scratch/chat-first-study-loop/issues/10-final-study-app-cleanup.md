# 10: Final study-app cleanup and legacy-route notices

**What to build:** Once chat parity is verified, the study app shows only the four permanent destinations: Sources, Wiki, System, and Settings. The old Dashboard, Quizzes, Progress, and Search pages are removed, old URLs explain where the work moved or redirect to the surviving destination, and dead components, styles, translations, and tests are gone.

**Blocked by:** 02 (merged Wiki search), 03 (study-app shell, merged System, and Approvals page), 06 (prose and code quiz modes in ATLAS chat), 07 (progress mastery widget in ATLAS chat).

**Status:** done

- [x] The study-app navigation shows exactly Sources, Wiki, System, and Settings.
- [x] The Dashboard, Quizzes, Progress, and Search pages, components, styles, and translation keys are removed rather than left unused.
- [x] Login lands on Wiki and the prominent Open ATLAS link remains available from the shell.
- [x] `/`, `/quizzes/*`, and `/progress/*` show a clear "This lives in ATLAS chat" notice with a deep link to the stable Study session.
- [x] `/search` redirects to Wiki while preserving the query and filters.
- [x] `/review` redirects to Approvals.
- [x] Existing quiz and attempt data remains stored and reachable through chat history tools; no read-only quiz or progress archive page is added.
- [x] API endpoints still consumed by ATLAS chat remain available even though their study-app pages are gone.
- [x] Settings, source viewing, citations, wiki workflows, audit, backups, and usage remain intact.
- [x] Playwright coverage is updated for the four-item navigation, Wiki landing, moved-route notices, redirects, and the Open ATLAS link; obsolete quiz, progress, search, and dashboard specs are removed or rewritten.
- [x] No dead links, orphaned routes, or unused page components remain.

## Comments

Implemented in `6ceeadd` (`feat(cleanup): remove legacy study-app pages and add moved notices`).

Verification:

- `npm --prefix frontend run build` — en/fr locale parity (689 keys), `tsc --noEmit`, Vite production build.
- `make lint` — ruff check/format and frontend typecheck.
- `make typecheck` — mypy (59 source files) and frontend typecheck.
- `uv run pytest -q` — 502 passed, including the untouched quiz/attempt/progress API, storage, MCP, and smoke-probe contract tests.
- `cd frontend && npx playwright test` — 19 passed. `system.spec.ts` verifies the exact four-item navigation, Wiki landing, Open ATLAS origin rendering, `/review` redirect, and `/`, `/quizzes`, `/quizzes/*`, `/progress`, and `/progress/*` moved-to-chat notices. `wiki-search.spec.ts` verifies `/search` redirects to `/wiki` while preserving `q`, `course`, `kind`, and `format`. Obsolete `quiz.spec.ts` and `progress.spec.ts` were removed.

The study-app navigation, routes, pages, components, CSS, locale keys, and API client helpers for Dashboard, Quizzes, Progress, and Search legacy pages are removed. The remaining Approvals short-answer review components now live under `Review*` names with `review.*` keys. Backend quiz/progress endpoints and stored attempts are unchanged, and the smoke probe still rejects any standalone progress archive surface. No code-review fixes were required; both axes reported no hard violations.
