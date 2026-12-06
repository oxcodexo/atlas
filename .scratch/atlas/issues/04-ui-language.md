# 04: UI language and localized diagnostics

**What to build:** The study app starts in English, and each user can switch to French from a new Settings page. App chrome, dates, course titles, statuses, job stages, API errors, health details, and doctor summaries come from stable codes and translated catalogs. Source text, quotes, filenames, user-entered source titles, and citation snippets are never machine-translated.

**Blocked by:** None (can start immediately).

**Status:** done

- [x] A migration adds `users.language` with `en` as the default and allows only `en` or `fr`; the login and session responses expose the language, and `PATCH /api/auth/me` changes it with a session and CSRF check.
- [x] The React app uses `react-i18next` with flat `en` and `fr` JSON catalogs and `keySeparator: false` so dotted diagnostic codes resolve. The language initializes from the session, switches from the Settings Profile section without a reload, and the anonymous login/loading screens use English.
- [x] App chrome and UI copy are translated: navigation, auth, dashboard, sources, source viewer, system page, settings, empty/loading/error states, file sizes, confirmation prompts, and accessibility labels. No hardcoded French remains in frontend source except source content, quotes, filenames, and user-entered titles.
- [x] Dates and numbers use the active locale (`en-US` or `fr-FR`), and `document.documentElement.lang` and the document title follow the language.
- [x] Course display titles are localized from stable course codes: the English UI shows the English presentation titles from ADR-0009 and the French UI shows the official French titles. Source titles stay exactly as entered.
- [x] API errors return a stable `code`, parameter `details`, and an English fallback `message`; every `ApiError` site and framework error handler follows the contract. The frontend translates by code with the message as fallback.
- [x] Health service details and doctor check summaries carry stable codes and parameters plus an English fallback, and the frontend translates them. Raw exception text such as `job.last_error` stays unlocalized under a Technical details disclosure.
- [x] Job stages are stored as stable codes (`queued`, `preparing`, `converting`, `fallback`, `saving_pages`, `done`, `archived`, `retry_scheduled`), the ingestion and retry paths write those codes, and the migration backfills the legacy French stage strings. Unknown legacy values still render through a raw fallback.
- [x] A source's text, Markdown, quotes, filename, and user-entered title are identical before and after a language switch; a test asserts this through the source viewer.
- [x] Frontend catalogs have identical key sets with no empty values, checked during the build; backend tests cover language update, diagnostic codes, and stage backfill; Playwright covers default English, switching to French, persistence after reload, and unchanged French source content.
- [x] README and `docs/operations.md` UI references are updated to the English labels and the new Settings entry point.

## Comments

- Implementation: `2341667` (`feat: add English-first UI language and localized diagnostics`).
- Review fixes: `0c45534` (`fix: address language and diagnostics review findings`).
- Verification: `uv run pytest` (80 passed), `uv run ruff check src tests migrations`, `uv run ruff format --check src tests migrations`, `uv run mypy src`, `npm --prefix frontend run build` (locale parity 266 keys, typecheck, Vite build), `cd frontend && npx playwright test` (2 passed: English default + French persistence; source fidelity across language switch).
