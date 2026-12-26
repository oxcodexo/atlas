# Library management and study-app redesign

Status: ready-for-agent
Feature: library-management-redesign
Date: 2026-12-19

## Problem Statement

The study app is now the library and operations surface, but it is still hard
to manage. Sources can be uploaded, reingested, replaced, and archived, but they
cannot be deleted, restored, or corrected: a wrong course, kind, title, or
sensitivity is permanent, archived sources are hidden but never recoverable, and
there is no way to remove material that should no longer exist. Wiki pages can
be created, edited, proposed, approved, deprecated, and reverted, but they
cannot be deleted, and there is no way to see what links or pending reviews a
deletion would affect.

The library is also hard to scan. Sources are a flat newest-first card list with
kind and format filters, even though the six courses map one-to-one to the six
tutors. Single-file upload and batch import appear as two separate import
surfaces, and there is no search, status/sensitivity filtering, or remembered
grouping. The Wiki home stacks search, create-note, draft-concept, lint, and
browse sections in one column.

The whole study app also looks dated and utilitarian: hand-written CSS, a single
light theme, a horizontal top bar, and no shared component vocabulary. The
student wants a modern, organized interface that still feels like ATLAS, works
on narrow screens, and supports a comfortable dark mode.

## Solution

Turn the study app into a manageable library and a modern application.

Sources gain a complete, audited lifecycle. **Archive** is replaced by
**Trash**: **Move to Trash** hides a whole source document and all its versions
from active use while keeping it restorable; Trash offers **Restore** and
**Delete permanently**. Trashed sources keep existing citation links working
through a read-only "In Trash" viewer, but are withdrawn from Sources, Wiki,
search, and chat/MCP; their generated wiki source page returns on Restore.
Permanent deletion requires a consequences dialog and is blocked while other
wiki pages cite the source as evidence. Title, course, kind, and sensitivity
become editable after upload, with guarded sensitivity changes and automatic
synchronization of the generated wiki page, tutor grouping, and indexes; moving
a source to another tutor moves its generated wiki page and keeps old links
working through redirects.

Wiki pages of type note, concept, synthesis, and report can be deleted after a
confirmation that lists incoming links and pending review items. Source pages
are not deletable from the Wiki — they follow their source. Deletion withdraws
pending review items, commits the removal to Git, and renders incoming links as
"page deleted"; Git history remains the recovery trail.

The Sources page is organized into collapsible tutor sections in fixed tutor
order, with a toolbar for metadata search and tutor/kind/format/status/sensitivity
filters stored in the URL, a separate Trash tab, and one **Add sources** dialog
that unifies single-file and batch import. The Wiki home becomes search-first,
with **New note** and **Draft concept** dialogs, a compact lint summary, and
filterable browse results.

The interface is rebuilt on Tailwind CSS v4 and shadcn/ui-style components on
Radix primitives with lucide icons, using CSS-variable design tokens. It evolves
the ATLAS green identity into refined light and dark surfaces, adopts a left
sidebar shell with a compact top bar, follows the system theme by default, and
offers a persisted Light/Dark/System toggle. All study-app pages are restyled.

The change keeps the four navigation items (Sources, Wiki, System, Settings),
the Wiki login landing, the Open ATLAS link, the separate Control UI login, the
sensitivity boundary, and the chat/MCP rules. Management operations stay in the
study-app UI; no new MCP tools are exposed to agents.

## User Stories

**Surfaces and theme**

1. As the student, I want a left sidebar with Sources, Wiki, System, and
   Settings, so that the four library and operations destinations are always
   clear.
2. As the student, I want the sidebar to collapse into a mobile drawer, so that
   the study app is usable on narrow screens.
3. As the student, I want a compact top bar with page context, Open ATLAS, the
   theme control, and my account, so that the primary actions stay reachable
   without cluttering the sidebar.
4. As the student, I want a prominent Open ATLAS link that still follows the
   browser origin, so that moving to chat works locally and remotely.
5. As the student, I want every study-app page redesigned consistently, so that
   Login, Sources, Source viewer, Wiki, System, Approvals, Settings, and moved
   notices feel like one product.
6. As the student, I want the interface to follow my operating system's
   light/dark preference on first visit, so that it matches my environment.
7. As the student, I want an explicit Light, Dark, or System toggle persisted per
   browser, so that my choice survives reloads.
8. As the student, I want readable contrast, visible keyboard focus, and
   accessible dialogs, menus, tabs, and switches, so that the redesigned UI is
   usable without a mouse and in either theme.
9. As the student, I want all new UI copy in English and French, so that the
   language setting stays complete.

**Source lifecycle: Trash and permanent delete**

10. As the student, I want **Move to Trash** to replace Archive, so that there is
    one clear source lifecycle instead of two similar hidden states.
11. As the student, I want existing archived sources to appear in Trash after
    the migration, so that previously hidden material becomes manageable again.
12. As the student, I want to move a source to Trash from its card and from the
    source viewer, so that cleanup is possible wherever I notice stale material.
13. As the student, I want Trash to operate on the whole source document and all
    of its versions together, so that newer and superseded versions never drift
    apart.
14. As the student, I want any queued or running ingestion jobs for a trashed
    document to be cancelled, so that hidden material does not keep processing.
15. As the student, I want trashed sources hidden from the Sources list, Wiki,
    search, and chat/MCP, so that they are truly out of active use.
16. As the student, I want the generated wiki source page of a trashed source to
    be withdrawn while it is in Trash, so that deleted material does not remain
    visible as reviewed knowledge.
17. As the student, I want existing citation links to a trashed source to open a
    read-only "In Trash" viewer with a Restore action, so that old citations do
    not become dead ends.
18. As the student, I want a Trash tab with each trashed document's metadata,
    version information, Restore, and Delete permanently actions, so that Trash
    is a clear, self-contained view.
19. As the student, I want Restore to return the document chain to its prior
    statuses, republish its generated wiki source page, and reindex it, so that
    restoring truly undoes the trash.
20. As the student, I want restoring an incomplete or failed source to requeue
    the work it still needs, so that recovered material becomes usable.
21. As the student, I want Trash actions per item with no Empty Trash button, so
    that I cannot accidentally purge the whole Trash at once.
22. As the student, I want **Delete permanently** to require a consequences
    dialog that names the source, its versions, stored file, extracted pages,
    embeddings, and generated wiki page, so that I understand what will be
    removed.
23. As the student, I want permanent deletion to remove all versions, stored
    files, extracted pages, chunks, embeddings, source page data, and the
    generated wiki page, so that no content remains active or stored.
24. As the student, I want permanent deletion to leave stored blobs intact when
    another remaining source version or pending batch item still references the
    same content, so that purging one document never breaks another.
25. As the student, I want permanent deletion blocked with a list of citing wiki
    pages when other wiki pages cite the source as evidence, so that approved
    provenance is never silently broken.
26. As the student, I want to retry permanent deletion after editing or removing
    the citations, so that the guard is actionable rather than permanent.
27. As the student, I want historical quiz review citations that mention a
    purged source to degrade gracefully as unavailable, so that old attempts and
    chat history do not crash.

**Source metadata editing**

28. As the student, I want to edit a source's metadata from its card or viewer,
    so that mistakes and changed classifications can be corrected without
    reuploading.
29. As the student, I want title, course, kind, and sensitivity editable, so
    that all presentation and boundary metadata can be managed.
30. As the student, I want metadata edits not to change the stored bytes, hash,
    format, or version number, so that the uploaded artifact remains immutable.
31. As the student, I want a title or kind change to refresh the generated wiki
    source page, its evidence, and its badges in place, so that wiki and library
    stay consistent.
32. As the student, I want a course change to move the source to the new tutor
    grouping and move its generated wiki source page to the new tutor namespace,
    so that the library and wiki organization stay aligned.
33. As the student, I want old wiki page links and URLs to keep working through
    aliases and redirects after a course move, so that moving a source does not
    break references.
34. As the student, I want aliases to survive wiki index rebuilds, so that
    redirects remain reliable after reindexing or restart.
35. As the student, I want a sensitivity change to show a confirmation explaining
    the local-only boundary, so that I understand its consequences before it is
    applied.
36. As the student, I want tightening a source to personal or restricted to
    immediately withdraw its generated wiki page, remove its embeddings, and
    exclude it from MCP/chat surfaces, so that the boundary is enforced.
37. As the student, I want loosening a source back to course sensitivity to
    republish its generated wiki page and reindex its embeddings, so that it
    becomes available to the permitted surfaces again.
38. As the student, I want a sensitivity change to require explicit
    acknowledgement at the API boundary, so that the guard cannot be bypassed by
    a plain field edit.
39. As the student, I want trashed sources to stay read-only until restored, so
    that metadata cannot be edited on hidden material.
40. As the student, I want metadata edits audited with actor and before/after
    values, so that changes to library classification are traceable.

**Sources organization and import**

41. As the student, I want Sources grouped into six tutor sections in fixed
    order (ADA, EULER, TURING, CODD, SHANNON, BERNERS), so that the library
    reflects the course/tutor structure.
42. As the student, I want each tutor section to show a source count, start
    expanded when non-empty, and hide empty tutors unless selected in the tutor
    filter, so that the page stays tidy.
43. As the student, I want the collapse state of tutor sections remembered per
    browser, so that my preferred layout persists.
44. As the student, I want a toolbar with a metadata search box and tutor, kind,
    format, status, and sensitivity filters, so that I can narrow the library
    quickly.
45. As the student, I want the search box to filter by source title and filename
    only, so that full-text passage search stays in Wiki where it belongs.
46. As the student, I want toolbar filters and search stored in the URL, so that
    a copied or reloaded Sources URL reproduces the same view.
47. As the student, I want a separate Trash tab to show trashed documents with
    Restore and Delete permanently, so that active and trashed material are
    clearly separated.
48. As the student, I want a primary **Add sources** button that opens one
    import dialog, so that single and batch uploads use one surface.
49. As the student, I want to drag and drop mixed PDF, DOCX, PPTX, Markdown,
    and image files into the dialog, so that importing many files stays quick.
50. As the student, I want the pre-upload table with auto-detected titles and
    kinds, a batch-default tutor/course and sensitivity, and per-file overrides,
    so that existing batch import behavior is preserved.
51. As the student, I want independent per-file progress, isolated failures and
    retries, and per-file duplicate Skip/Add-as-new-version choices in the
    dialog, so that nothing regresses from batch import.
52. As the student, I want completed batches hidden from the dialog after
    completion, so that only batches still needing attention remain visible.
53. As the student, I want the old single-file upload form removed from the
    page, so that there is no ambiguous second intake surface.
54. As the student, I want source cards to keep the source viewer link, version
    badge, reingest, and replace flows, with Edit and Move to Trash added, so
    that existing source operations keep working.

**Wiki management and home**

55. As the student, I want Wiki home to lead with one prominent search box, so
    that searching is the primary Wiki action.
56. As the student, I want New note and Draft concept buttons to open dialogs,
    so that create forms no longer occupy permanent space on the index.
57. As the student, I want search state in the URL and results grouped into Wiki
    pages and Source passages, so that existing merged search behavior is
    preserved.
58. As the student, I want browse results filterable by tutor, page type, and
    status, so that scanning the wiki stays organized.
59. As the student, I want a compact lint summary with expandable details, so
    that lint status is visible without dominating the page.
60. As the student, I want a Delete action on note, concept, synthesis, and
    report pages, so that obsolete wiki content can be removed.
61. As the student, I want no Delete action on source pages and an explanation
    that they follow the source, so that backfill and evidence ownership stay
    consistent.
62. As the student, I want the delete confirmation to list incoming links and
    pending proposals or approvals for the page, so that I understand the impact
    before deleting.
63. As the student, I want confirming deletion to remove the page from the wiki
    and its index, commit the deletion to Git, and withdraw its pending review
    items, so that deletion is durable and review-safe.
64. As the student, I want incoming links to a deleted page to render as "page
    deleted", so that dangling links are understandable.
65. As the student, I want existing Wiki create, edit, propose, approve,
    deprecate, revert, evidence, and history flows to keep working, so that the
    knowledge workflow is not disrupted.

**Security, audit, and preserved behavior**

66. As the student, I want all new management operations available only in the
    study-app UI with session and CSRF protection, so that destructive actions
    stay under my direct control.
67. As the student, I want no MCP or chat tools for source trash, restore,
    purge, metadata edit, or wiki delete, so that agents cannot manage the
    library on my behalf.
68. As the student, I want trashed, personal, and restricted sources excluded
    from MCP source reads and searches, so that the chat boundary stays intact.
69. As the student, I want source trash, restore, purge, metadata edit, and wiki
    page delete recorded in the audit log and visible on System, so that
    operations remain traceable.
70. As the student, I want existing source viewer, citation anchors, batch
    import, wiki search, System, Approvals, Settings, backups, audit, usage, and
    Open ATLAS behavior preserved, so that the redesign does not regress
    operations.
71. As the student, I want the study app to keep landing on Wiki after login
    and keep the four navigation destinations, so that the chat-first surface
    split stays intact.
72. As the student, I want the UI fully responsive and the existing en/fr locale
    parity maintained, so that the app stays usable and translatable.

## Implementation Decisions

- **Terminology and ADR alignment:** Update `GLOSSARY.md` with **Trash**,
  **Delete permanently**, **Restore**, and **Source metadata**, and replace the
  `archived` source/batch-item state with `trashed`. Keep the four-destination
  study-app surface, Wiki landing, Open ATLAS origin logic, separate Control UI
  login, Python-owned Git wiki, tiered review/evidence gates, and per-scope MCP
  token model from ADR-0008 and ADR-0015. Record the frontend design-system
  decision (Tailwind v4 + Radix-based components + sidebar/theme) in a new ADR,
  and note that this feature amends ADR-0015's preserved "replace/archive"
  behavior by replacing Archive with Trash. Update README and operations docs.
- **Source lifecycle model:** Replace the archived status with a document-level
  **Trash** state distinct from each version's ingest lifecycle status, so
  trashing and restoring every version in a document chain preserves the exact
  prior states (ready, failed, superseded). A migration maps existing archived
  sources into Trash; because archived rows lost their earlier status, restore
  infers a safe prior state (ready when extracted pages exist, otherwise a state
  that requires reingest). All versions of the same document share the trash
  state and Trash entries show one document, not individual versions.
- **Trash visibility contract:** Trashed sources are excluded from active source
  listings, source search and retrieval, wiki browse/search/embedding
  eligibility, and MCP source/assessment reads. Their detail and page endpoints
  still resolve for citation links, returning the trashed state so the viewer
  renders read-only with a Restore action. The generated wiki source page is
  withdrawn while its source is trashed (excluded from wiki browse/search/
  embeddings and not recreated by startup backfill) while keeping its Markdown
  and Git history; Restore republishes it with the same identity. Trashing
  cancels queued/running ingestion jobs; Restore requeues ingestion for versions
  that were not ready.
- **Permanent delete contract:** Add a study-app-only purge operation on
  trashed documents. It removes all versions, stored files (only content-addressed
  blobs no other remaining source version or pending batch item references),
  extracted source pages, chunks, embeddings, and the generated wiki page from
  the wiki repository, index, and Git history, and clears nullable references on
  batch items. It must return a structured conflict listing citing wiki pages
  when any other wiki page's evidence references any version of the document;
  the source's own generated page is excluded from that guard. Quiz-item
  citation payloads are snapshots and render unavailable sources gracefully.
  Purge is per-item only; there is no Empty Trash. Existing single-file and
  batch APIs remain compatible for active sources.
- **Source metadata editing contract:** Add a study-app-only metadata update
  operation accepting title, course, kind, and sensitivity; stored bytes, hash,
  format, and version are unchanged. Reject edits for trashed sources. Validate
  all enums and length limits; audit the actor and before/after values. Title
  and kind changes refresh the generated wiki page in place. Course changes
  update the source's tutor placement and move/rewrite its generated wiki page
  into the new course namespace. A sensitivity change requires an explicit
  acknowledgement flag, re-applies the boundary immediately: tightening to
  personal/restricted withdraws the generated wiki page and removes embeddings;
  loosening back to course republishes the page and queues embedding indexing;
  local-only study-app search behavior for sensitive sources is unchanged.
- **Wiki redirects:** When a generated source page moves to a new tutor, store
  aliases in the page's Markdown frontmatter so the index rebuild preserves
  them. Wiki page lookup resolves alias IDs/paths to the current page, the UI
  redirects old `/wiki/:pageId` URLs to the moved page, relative and wiki links
  targeting the old path resolve to the new page, and subsequent moves keep
  prior aliases. Title/kind edits keep page identity stable.
- **Wiki deletion contract:** Add a study-app-only delete operation for pages of
  type note, concept, synthesis, and report; reject source pages with a clear
  error explaining they follow their source. A pre-delete impact query returns
  incoming link summaries and pending review items for the page. Deletion
  writes a Git commit with actor and page metadata, removes the Markdown file and
  index rows (links, evidence, embeddings, concepts), and withdraws pending
  review items so they are no longer pending. Incoming links remain in other
  pages and render as unresolved/"page deleted". Git history is the recovery
  record; no Wiki Trash or UI undo is added.
- **Sources page and Add sources dialog:** Sources lists only active latest
  versions grouped by tutor in fixed order; non-empty sections start expanded,
  empty sections are hidden unless the tutor filter selects them, counts are
  shown, and collapse state is stored in browser storage. The toolbar's metadata
  search (title/filename) and tutor/kind/format/status/sensitivity filters live
  in URL query state. Trash is a separate tab whose data comes from a trash view
  of the source list API. The header **Add sources** button opens a large dialog
  (full-screen on mobile) wrapping the existing durable batch contract for one
  or many files: drag-and-drop, editable pre-upload table with defaults and
  per-file overrides, auto-detected title/kind, per-file progress, isolated
  retry, and per-file duplicate Skip/Add-as-new-version. Completed batches are
  hidden from the dialog and no completion "Ask ATLAS about these sources"
  `?draft=` link is rendered (the backend `draft_prompt` field remains for API
  compatibility). Remove the legacy single-file upload form from the UI while
  keeping the backend endpoint. Source cards show Edit and Move to Trash
  alongside the existing open, reingest, and version flows.
- **Wiki home organization:** Keep the existing merged search endpoint and its
  grouped Wiki page / Source passage results, filters, URL state, `<mark>`
  snippets, and citation links. Move note creation and concept drafting into
  dialogs launched from the Wiki header. Keep browse filters (tutor, type,
  status) in the URL; summarize lint in a compact expandable panel. Wiki page
  view gains a Delete action only for eligible page types, with a confirmation
  dialog showing the impact lists returned by the API.
- **Frontend stack and design system:** Add Tailwind CSS v4 with the Vite plugin,
  shadcn/ui-style local components built on Radix primitives (dialog, alert
  dialog, tabs, dropdown menu, tooltip, switch, select), and lucide icons.
  Replace the hand-written stylesheet approach with CSS-variable design tokens
  for light and dark themes and reusable components for buttons, cards, badges,
  inputs, tables/lists, dialogs, and states. Remove unused legacy CSS instead of
  layering over it. Keep React, Vite, React Router, and react-i18next; do not
  add a backend framework or change the API stack.
- **Shell and theme:** Adopt a left sidebar shell for the four destinations with
  a compact top bar containing page context, theme control, account menu, and a
  prominent Open ATLAS link. The sidebar becomes a mobile drawer. Theme follows
  `prefers-color-scheme` by default; a Light/Dark/System control is persisted per
  browser in local storage, applied before first paint to avoid flashes, and
  drives a root theme class. Design direction evolves the ATLAS green accent and
  "A" mark with refined neutral surfaces, crisp borders, clear hierarchy,
  comfortable compact density, and subtle elevation in both themes.
- **Routing and i18n preservation:** Keep `/wiki` login landing, the exact four
  navigation items, existing routes/redirects (`/search`, `/review`, moved
  notices, `/system/approvals`), and Open ATLAS behavior. Add en/fr translation
  keys for all new copy using the glossary vocabulary (for example French
  "Corbeille"/"Restaurer"/"Supprimer définitivement") with locale parity enforced
  by the build. Keep stable `data-testid` hooks for language-sensitive actions
  and add new ones for new dialogs/tabs/sections.
- **Audit and boundaries:** Write audit rows for successful source trash,
  restore, metadata update, permanent delete, and wiki page deletion, including
  actor, target, and relevant details, readable through the existing System
  audit/usage surface. All new write endpoints require the existing session and
  CSRF protections. Do not add MCP tools, scope-guard rules, or gateway config
  changes; ensure existing MCP source search/read tools exclude trashed sources
  as well as personal/restricted ones. Existing batch, viewer, wiki provenance,
  review, quiz/progress, system, approval, settings, backup, and chat behaviors
  stay intact.

## Testing Decisions

A good test asserts externally observable behavior at the highest useful seam.
Do not lock down private helpers, SQL text, CSS implementation details, or
component internals; browser tests use stable test IDs where copy is language
sensitive.

- **Study-service HTTP API seam (existing):** Extend the existing pytest suite
  that runs the real FastAPI app against PostgreSQL via testcontainers with
  migrations, fake conversion, fake upstream, and real workers. Cover:
  - migration chain and archived-to-Trash mapping, idempotent upgrades, and
    existing data preservation;
  - whole-document trash/restore across version chains, jobs cancelled and
    requeued, active list/search/wiki/MCP exclusion, generated page withdrawal
    and return, citation endpoints resolving in Trash state;
  - permanent delete removal of rows/files/wiki page/Git commit, shared-blob
    reference protection, blocking with citing-page payload, retry after
    citation removal, and graceful quiz citation degradation;
  - metadata edits for all four fields, audit rows, generated page sync, course
    move with alias resolution across reindex, sensitivity tightening/loosening
    boundary effects on wiki/embeddings/MCP/search, acknowledgement requirement,
    and rejection on trashed sources;
  - wiki delete impact results, source-page rejection, pending review
    withdrawal, commit/history behavior, incoming-link missing state, and
    unchanged existing wiki flows;
  - MCP and search contract tests proving trashed and sensitive sources stay
    hidden.
  Reuse the existing source ingestion/version/batch, wiki, sensitivity, search,
  review, audit, and MCP test patterns and fixtures rather than a new harness.
- **Playwright browser seam (existing):** Extend the existing suite against the
  built SPA and disposable server. Cover:
  - sidebar navigation with exactly four items, responsive drawer behavior,
    mobile viewport, theme selection following system/light/dark and persisting
    across reload, and Open ATLAS still origin-aware;
  - Sources tutor grouping order/counts/empty hiding/collapse persistence,
    metadata search and URL-backed filters, Add sources dialog with existing
    batch flows (pre-upload table, metadata override, progress, retry, duplicate
    Skip/Add as new version, completion deep link), Edit metadata dialog including
    sensitivity confirmation and redirected old wiki links, Move to Trash from
    card/viewer, Trash tab Restore and consequences modal, blocked purge with
    citing pages, and read-only In Trash source viewer;
  - Wiki search-first home with New note and Draft concept dialogs, browse
    filters and lint summary, delete action only on eligible pages, impact
    confirmation with backlinks/pending reviews, deleted-link state, and no
    delete action on source pages;
  - updated existing specs for login/Wiki landing, Open ATLAS origins, moved
    route notices, merged Wiki search, batch import, citations, sensitivity,
    System/Approvals, settings, and the new shell selectors.
  Keep existing Playwright flows and test IDs where practical; update selectors
  only where the redesigned DOM or copy genuinely changes. No new frontend unit
  test harness is added.
- **Build and static checks:** `npm --prefix frontend run build` must pass
  locale parity, TypeScript, and the Vite production build; backend ruff, mypy,
  and pytest suites must stay green. Manual visual check in both themes at
  desktop and mobile widths is expected for the redesign.

## Out of Scope

- Wiki page move/reclassify as a user action (only the generated source page
  follows its source's course change) and bulk/multi-select Wiki or Sources
  actions.
- A Wiki Trash/undo UI; deleted wiki pages recover through Git history only.
- Source batch history management and Empty Trash bulk permanent deletion.
- Full-text source-content search on the Sources page; passage search remains in
  Wiki.
- MCP/chat tools for management operations, chat upload ingestion, or any change
  to the chat-first learning surfaces, quizzes, progress, approvals, or
  scope-guard/gateway policy.
- Changes to source conversion, chunking, deduplication rules, the six-course
  topology, tutor identities, or the sensitivity boundary semantic rules.
- Restyling the OpenClaw Control UI, adding more themes than light/dark, or
  changing the two-surface authentication model.

## Further Notes

- **Amends existing decisions:** This spec amends ADR-0015's preserved
  "replace/archive" behavior by replacing Archive with Trash while keeping the
  two-surface split, four destinations, Wiki landing, Open ATLAS link, and
  agents' read-only boundary. Add an ADR for the Tailwind v4 + Radix design
  system, sidebar shell, and theme strategy.
- **Storage safety risk:** Source files are content-addressed and can be shared
  by versions or pending batch items. Permanent deletion must never remove a
  blob still referenced elsewhere; test shared-blob cases explicitly.
- **Wiki backfill risk:** Startup backfill republishes source pages from ready
  course sources, so both trashed sources and tombstoned/deleted sources must be
  excluded from backfill and retrieval; Restore must republish idempotently.
- **Alias risk:** Course moves change the generated page's course-namespaced ID
  and path. Aliases must be persisted in Markdown so they survive index rebuild,
  and repeated moves must not overwrite earlier aliases.
- **Sensitivity transition risk:** Moving a source from course to personal or
  restricted must remove it from embeddings and the published wiki before it is
  considered safe; loosening back to course queues embedding work that can fail
  and retry. Keep local-only behavior and sensitivity warnings intact.
- **Migration risk:** Archived rows have no stored prior status. The migration
  must map them to Trash safely and make failed/incomplete sources reingest on
  Restore rather than pretending they are ready.
- **UI risk:** The redesign touches every page and the Playwright suite. Keep the
  existing test IDs and workflows as anchors, migrate selectors in the same
  change, verify en/fr parity, keyboard focus, contrast in both themes, and
  mobile layout. New component dependencies must install cleanly with the
  existing npm/Vite build.
- **Triage:** Ready for agent breakdown into tracer-bullet implementation
  tickets.
