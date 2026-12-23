# 05: Source metadata editing with guarded sensitivity sync

**What to build:** Make source metadata editable for active sources: title, kind, and sensitivity, through an Edit metadata dialog on cards and the viewer (course editing follows in ticket 06). Edits leave stored bytes, hash, format, and version untouched. Title and kind changes refresh the generated wiki source page in place. Sensitivity changes require a local-only warning confirmation and explicit API acknowledgement, then immediately apply the boundary: tightening to personal or restricted withdraws the generated page and removes embeddings, while loosening back to course republishes the page and queues embedding indexing. Trashed sources stay read-only, every successful change is audited, and validation errors are clear.

**Blocked by:** 03 — Source Trash and Restore lifecycle

**Status:** done

- [x] An Edit metadata dialog on active source cards and the viewer edits title, kind, and sensitivity with validation; trashed sources remain read-only and the API rejects edits to them.
- [x] Metadata edits do not modify stored bytes, SHA-256 hash, media format, or version number; title and kind changes refresh the generated wiki source page's title, frontmatter, evidence, and badges without changing page identity.
- [x] Sensitivity changes require a confirmation explaining the local-only boundary and an explicit acknowledgement in the request; tightening to personal or restricted withdraws the generated wiki page and removes embeddings while keeping the source excluded from MCP/chat, and loosening to course republishes the page and queues embedding indexing.
- [x] Validation rejects invalid fields; successful edits are audited with actor and before/after values; local study-app search behavior for personal and restricted sources and existing sensitivity tests remain intact.
- [x] The dialog, guard flow, wiki and embedding synchronization, audit entries, English/French copy, and API contracts are covered by pytest and Playwright tests; docs and glossary are updated.


## Comments

- Implemented in `afd8189` (`Add guarded source metadata editing`) with code-review follow-ups in `67bc8b1` (`Address source metadata review findings`).
- `PATCH /api/sources/{source_id}` updates `title`, `kind`, and `sensitivity` across every version of the document without touching stored bytes, SHA-256 hash, media format, filename, or version; active-only (`409 source.trashed` otherwise) with session + CSRF enforcement.
- Validation uses a strict payload (`extra="forbid"`), explicit `source.invalid_title` / `source.invalid_kind` / `source.invalid_sensitivity` / `source.invalid_metadata` errors, `source.sensitivity_ack_required` for unacknowledged sensitivity changes, and documented OpenAPI enums/limits.
- Successful edits write one `source.metadata_update` audit row with actor, before/after values, changed fields, acknowledgement flag when sensitivity changes, and document/version context; no-op edits write no audit.
- Title/kind edits refresh the generated wiki source page, frontmatter, evidence, and badges in place with stable page identity and only refresh the affected page embedding. Wiki synchronization failures fail closed (`503 source.metadata_sync_failed`) and roll back metadata, audit, and embedding purge; embedding refresh failures are logged and queued for background backfill.
- Tightening to `personal` or `restricted` requires `sensitivity_acknowledged: true`, atomically withdraws the generated page and deletes chunk/page embeddings (preserving Markdown/Git history and page identity), while keeping owner-local search working and MCP/chat excluded. Loosening back to `course` republishes the page and queues an embedding backfill job without blocking on provider calls.
- Frontend `EditSourceMetadataDialog` on active cards and the viewer validates title, shows the local-only sensitivity warning and acknowledgement checkbox on change, blocks submit until acknowledged, renders localized API errors, and stays read-only for trashed sources; English/French copy added.
- Tests: `tests/test_source_metadata.py` (19 tests) covers auth/CSRF/404/trashed, validation/OpenAPI contract, title/kind wiki refresh and artifact/version immutability, all-version edits, audit rows/no-op, tightening guard/withdrawal/embedding purge/local search/MCP exclusion, sensitive title/kind refresh, loosening republish + queued backfill processing, fail-closed wiki sync rollback, and embedding refresh failure tolerance. `frontend/e2e/source-metadata.spec.ts` covers card/viewer dialogs, validation, sensitivity warning/ack guard, payload contract, updated UI, trashed read-only state, and French copy.
- Verified:
  - `uv run pytest -q --disable-warnings --tb=short` — 555 passed
  - `uv run ruff check src tests migrations scripts` and `uv run ruff format --check src tests migrations scripts`
  - `uv run mypy src` — 59 source files clean
  - `npm --prefix frontend run build` — locale parity (771 keys), typecheck, and Vite build clean
  - `cd frontend && npx playwright test` — 30 passed
- Docs updated: `README.md`, `docs/operations.md`, `docs/adr/0015-chat-first-study-loop.md`, and `GLOSSARY.md` document metadata editing, validation, fail-closed wiki sync, embedding backfill, sensitivity boundary sync, and audit behavior.
