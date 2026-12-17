# 08: Sources batch import

**What to build:** Sources accepts a batch of multiple mixed PDF, DOCX, PPTX, and image files. The student chooses one default tutor/course and sensitivity, reviews and edits each file before upload, watches independent per-file progress, retries a failed file without restarting the batch, and can open a prefilled conversation about the completed sources.

**Blocked by:** 03 (study-app shell, merged System, and Approvals page).

**Status:** done

- [x] Sources accepts multiple files in one batch, including mixed PDF, DOCX, PPTX, and image formats.
- [x] One tutor/course is the batch default, and each file can override its course and sensitivity before upload.
- [x] Each file's title and pedagogical kind are auto-detected from its filename and extension, prefilled in the pre-upload table, and editable.
- [x] The batch has a default sensitivity with a clear local-only warning when personal or restricted material is selected.
- [x] Personal and restricted files remain local-only and excluded from embeddings and MCP; chat cannot ingest or quiz them.
- [x] Empty, unsupported, oversized, and otherwise invalid files fail at the affected row with a clear error.
- [x] Batch creation and per-file ingestion are durable across reloads through the study service and worker, not frontend-only parallel uploads.
- [x] Each file has independent queued, converting, ready, and failed states with per-file progress; one failure does not cancel the rest of the batch.
- [x] A failed file can be retried without re-uploading or restarting the successful files.
- [x] A duplicate content hash is isolated to the affected file and does not fail the batch; Skip and Add-as-new-version choices are delivered by ticket 09.
- [x] The completed batch offers **Ask ATLAS about these sources** with a `?draft=` deep link to the stable Study session; no chat message is sent automatically.
- [x] Wiki concept drafting remains a manual study-app action and does not run automatically after import.
- [x] The existing source viewer, citation anchors, replace/archive flow, badges, filters, and local-only warnings keep working.
- [x] API, worker, and browser coverage verify mixed formats, defaults and overrides, auto-detected metadata, per-file progress, isolated failure and retry, reload recovery, sensitivity enforcement, no auto-drafting, and the completion deep link.

## Comments

Implemented in `b26fc06` (`feat(sources): add durable batch import with per-file progress and retry`) with review fixes in `05a1cd7` (`fix(sources): tighten batch import retry state and shared upload flow`).

Verification performed:
- `uv run ruff check src tests migrations scripts` — passed
- `uv run ruff format --check src tests migrations scripts` — passed
- `uv run mypy src` — passed
- `uv run pytest -q` — 498 passed
- `npm --prefix frontend run build` — passed (locale parity 932 keys, TypeScript, Vite build)
- `cd frontend && npx playwright test` — 22 passed (including `source-batch.spec.ts` mixed batch, metadata edit, defaults/overrides, progress, reload, retry, oversized row error, and completion `?draft=` link coverage)
