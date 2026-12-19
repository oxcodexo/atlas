# 03: Source Trash and Restore lifecycle

**What to build:** Replace Archive with a reversible, document-level Trash lifecycle. The student can move a whole source document (all versions) to Trash from its card or the viewer, see it in a dedicated Trash tab, and restore it. Trashed material disappears from active Sources, Wiki, search, embeddings, and MCP; its generated wiki source page is withdrawn without losing its Markdown or Git history; existing citation links open a read-only In Trash viewer with Restore. Existing archived rows migrate into Trash. Queued or running jobs are cancelled on trash and requeued on restore where needed. Trash and Restore are audited.

**Blocked by:** 02 — Sources organization, unified Add sources dialog, and source viewer redesign

**Status:** ready-for-agent

- [ ] Archive is replaced by Move to Trash; the migration maps existing archived sources into Trash while preserving document grouping; trash state is document-level and Restore recovers each version's prior lifecycle state, inferring a safe reingest state where the pre-archive status was lost.
- [ ] Move to Trash acts on the whole document and its versions, cancels queued or running ingestion for those versions, and hides the document from active listings, source search and retrieval, Wiki browse/search/embeddings, and MCP source and assessment reads.
- [ ] The generated wiki source page is withdrawn from Wiki browse/search/embeddings and skipped by startup backfill while its source is trashed, while its Markdown and Git history are preserved.
- [ ] Source detail and page endpoints still resolve for citations, and the viewer renders a read-only In Trash state with Restore instead of edit or ingestion actions.
- [ ] The Trash tab lists trashed documents with metadata and version information and offers Restore; Restore returns the chain to its prior states, republishes the generated wiki source page with the same identity, restores active visibility and indexes, and requeues incomplete ingestion.
- [ ] Trash and Restore write audit rows visible through System; no new MCP tools are added; MCP and search tests prove trashed and sensitive sources stay hidden; glossary and operations copy move from archived to trashed; API, migration, and Playwright tests cover the lifecycle.
