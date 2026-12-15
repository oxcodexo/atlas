# 08: Sources batch import

**What to build:** Sources accepts a batch of multiple mixed PDF, DOCX, PPTX, and image files. The student chooses one default tutor/course and sensitivity, reviews and edits each file before upload, watches independent per-file progress, retries a failed file without restarting the batch, and can open a prefilled conversation about the completed sources.

**Blocked by:** 03 (study-app shell, merged System, and Approvals page).

**Status:** ready-for-agent

- [ ] Sources accepts multiple files in one batch, including mixed PDF, DOCX, PPTX, and image formats.
- [ ] One tutor/course is the batch default, and each file can override its course and sensitivity before upload.
- [ ] Each file's title and pedagogical kind are auto-detected from its filename and extension, prefilled in the pre-upload table, and editable.
- [ ] The batch has a default sensitivity with a clear local-only warning when personal or restricted material is selected.
- [ ] Personal and restricted files remain local-only and excluded from embeddings and MCP; chat cannot ingest or quiz them.
- [ ] Empty, unsupported, oversized, and otherwise invalid files fail at the affected row with a clear error.
- [ ] Batch creation and per-file ingestion are durable across reloads through the study service and worker, not frontend-only parallel uploads.
- [ ] Each file has independent queued, converting, ready, and failed states with per-file progress; one failure does not cancel the rest of the batch.
- [ ] A failed file can be retried without re-uploading or restarting the successful files.
- [ ] A duplicate content hash is isolated to the affected file and does not fail the batch; Skip and Add-as-new-version choices are delivered by ticket 09.
- [ ] The completed batch offers **Ask ATLAS about these sources** with a `?draft=` deep link to the stable Study session; no chat message is sent automatically.
- [ ] Wiki concept drafting remains a manual study-app action and does not run automatically after import.
- [ ] The existing source viewer, citation anchors, replace/archive flow, badges, filters, and local-only warnings keep working.
- [ ] API, worker, and browser coverage verify mixed formats, defaults and overrides, auto-detected metadata, per-file progress, isolated failure and retry, reload recovery, sensitivity enforcement, no auto-drafting, and the completion deep link.
