# 02: Sources organization, unified Add sources dialog, and source viewer redesign

**What to build:** Organize the Sources page around the six tutors and one import surface. Rebuild Sources with the new design system into collapsible tutor sections, a URL-backed toolbar with metadata search and tutor/kind/format/status/sensitivity filters, and a header **Add sources** dialog that handles one or many files through the existing durable batch contract. Fold the legacy single-file upload form into that dialog while keeping the backend single-file contract compatible. Restyle source cards and the source viewer, preserving citations, page navigation, evidence, version/replace, reingest, local-only warnings, and badges. Existing source actions, including interim Archive until ticket 03, keep working.

**Blocked by:** 01 — Design-system foundation, sidebar shell, and theme

**Status:** done

- [x] Active sources are grouped by tutor in fixed order (ADA, EULER, TURING, CODD, SHANNON, BERNERS); each non-empty section starts expanded with a count; empty tutors are hidden unless selected in the tutor filter; collapse state persists per browser.
- [x] The toolbar search filters by source title and filename; tutor, kind, format, status, and sensitivity filters plus the query are stored in the URL and reproduced on reload or copied link.
- [x] The **Add sources** dialog supports drag-and-drop and mixed PDF, DOCX, PPTX, Markdown, and image selection for one or many files using the existing batch API; pre-upload table, default and per-file course/sensitivity overrides, auto-detected title/kind, per-file progress, isolated retries, and per-file duplicate Skip/Add as new version all work.
- [x] The legacy single-file upload form is removed from the UI; the backend single-file upload contract remains available.
- [x] Source cards and the source viewer use the new components and preserve citation anchors, page navigation, evidence, replace/new-version, reingest, local-only warnings, badges, and existing actions.
- [x] Loading, empty, filtered-empty, and error states are restyled consistently; stable test IDs exist for new interactions; English/French parity holds; updated source, batch, citation, and format Playwright and API tests pass.


## Comments

Implemented in `0fc117e` (tutor-grouped Sources page, URL-backed search and filters, unified Add sources dialog, restyled source cards and viewer, updated en/fr copy, and Playwright coverage) and `1959bdd` (code-review fixes).

Verification:

- `npm --prefix frontend run build` — locale parity (721 keys), `tsc --noEmit`, and Vite production build pass.
- `cd frontend && npx playwright test` — 26 passed (includes new `e2e/sources-organization.spec.ts` coverage for tutor order/counts/empty hiding, collapse persistence, URL-backed filters/search and copied links, drag-and-drop mixed files, mobile full-screen dialog, and cleared staging on close; updated batch, citation, format, and sensitivity specs).
- `uv run pytest tests/test_sources.py tests/test_source_batches.py -q` — 18 passed (backend single-file and batch APIs unchanged and compatible).
- Code review (Standards + Spec) fixes: removed impossible `superseded` status filter and dead status-class export, scoped batch loading/polling to an open dialog and cleared staged files/errors on close, derived badge variant type from `BadgeProps`, deduplicated batch updates and toolbar filter markup, and clarified the status filter label as active statuses.


## Comments

Follow-up: removed the completion "Ask ATLAS about these sources" `?draft=` link from the dialog at the user's request in `f77083b`, and hid completed batch cards (`Import batch` / ready-failed summary / `Completed`) from the dialog in `53b2af9`. Batches still in progress, pending duplicates, or with retryable failed items remain visible so retries stay available. The backend `draft_prompt` field remains for API compatibility but is no longer rendered in the UI.

Verification: `npm --prefix frontend run build` (locale parity, 720 keys; TypeScript; Vite build) and `cd frontend && npx playwright test` (26 passed, including updated batch spec asserting the completed batch card and completion link do not render).


## Comments

Added end-to-end Markdown (`.md` / `text/markdown`) source support at the user's request in `1336ae4`: backend upload and batch acceptance, derived `md` format, filename kind detection, Docling conversion and fixture, source viewer replacement input sharing `SUPPORTED_ACCEPT`, Sources format badge/filter with locale parity, and updated specs/docs. The Sources page, Add sources dialog, viewer, search, and ingestion flow now treat Markdown like the other local formats; the `ada_notes.md` fixture is converted by Docling into a single page with text and table blocks.

Verification:

- `uv run pytest tests/test_formats.py tests/test_sources.py tests/test_source_batches.py tests/test_docling.py -q` — 39 passed (including real Docling Markdown conversion and worker ingestion to a ready `md` source with one page and a table block).
- `npm --prefix frontend run build` — locale parity (721 keys), `tsc --noEmit`, and Vite build pass.
- `cd frontend && npx playwright test` — 26 passed (updated format and Add sources dialog specs cover the Markdown badge/filter and `.md` upload acceptance).
- `uv run ruff check src tests migrations scripts` and `uv run ruff format --check src tests migrations scripts` — pass.
