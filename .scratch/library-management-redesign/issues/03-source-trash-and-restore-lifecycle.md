# 03: Source Trash and Restore lifecycle

**What to build:** Replace Archive with a reversible, document-level Trash lifecycle. The student can move a whole source document (all versions) to Trash from its card or the viewer, see it in a dedicated Trash tab, and restore it. Trashed material disappears from active Sources, Wiki, search, embeddings, and MCP; its generated wiki source page is withdrawn without losing its Markdown or Git history; existing citation links open a read-only In Trash viewer with Restore. Existing archived rows migrate into Trash. Queued or running jobs are cancelled on trash and requeued on restore where needed. Trash and Restore are audited.

**Blocked by:** 02 — Sources organization, unified Add sources dialog, and source viewer redesign

**Status:** done

- [x] Archive is replaced by Move to Trash; the migration maps existing archived sources into Trash while preserving document grouping; trash state is document-level and Restore recovers each version's prior lifecycle state, inferring a safe reingest state where the pre-archive status was lost.
- [x] Move to Trash acts on the whole document and its versions, cancels queued or running ingestion for those versions, and hides the document from active listings, source search and retrieval, Wiki browse/search/embeddings, and MCP source and assessment reads.
- [x] The generated wiki source page is withdrawn from Wiki browse/search/embeddings and skipped by startup backfill while its source is trashed, while its Markdown and Git history are preserved.
- [x] Source detail and page endpoints still resolve for citations, and the viewer renders a read-only In Trash state with Restore instead of edit or ingestion actions.
- [x] The Trash tab lists trashed documents with metadata and version information and offers Restore; Restore returns the chain to its prior states, republishes the generated wiki source page with the same identity, restores active visibility and indexes, and requeues incomplete ingestion.
- [x] Trash and Restore write audit rows visible through System; no new MCP tools are added; MCP and search tests prove trashed and sensitive sources stay hidden; glossary and operations copy move from archived to trashed; API, migration, and Playwright tests cover the lifecycle.

## Comments

- Implemented in `8f6c59a` (`Add reversible source Trash and Restore lifecycle`) with review follow-ups in `9435e67` (`Fix source Trash review findings`).
- Migration inference now marks older archived versions of a document `superseded`, the latest archived version with pages `ready`, and all other archived versions `queued`.
- Active duplicate detection ignores trashed sources so re-uploading bytes from Trash creates an active source; Wiki lint validates links against withdrawn pages without reporting on them; withdrawn review submissions use `review.page_withdrawn`; locale and frontend status coverage include `withdrawn` and `cancelled`; Sources tab/filter URL updates read the live URL to avoid stale-param navigation races.
- Verified:
  - `uv run pytest -q` — full backend suite passed (including new migration, API, batch, wiki, review, MCP, embedding, and search coverage)
  - `uv run ruff check src tests migrations scripts` and `uv run ruff format --check src tests migrations scripts`
  - `uv run mypy src` — 59 source files clean
  - `npm --prefix frontend run check:locales` — en/fr match (732 keys)
  - `npm --prefix frontend run typecheck` and `npm --prefix frontend run build`
  - `npm --prefix frontend run e2e` — 27 passed
  - Targeted `e2e/source-format.spec.ts` stress run — 10 passed
