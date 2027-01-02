# ADR-0015: Chat-first study loop; study app as library and operations

- Status: Accepted; amended 2026-12-19 by ADR-0016 (built-in dashboard widget sandbox origin; MCP Apps and custom plugin UI remain rejected); amended 2026-12-21 by the library management redesign (Archive is replaced by the reversible Trash/Restore lifecycle); amended 2026-12-23 for per-item permanent source deletion with a citation guard and guarded source metadata editing with sensitivity synchronization; amended 2026-12-24 for course-change wiki source page moves and alias redirects; amended 2026-12-27 by ADR-0018 (public Caddy ingress and generic Control UI/sandbox origins); amended 2027-01-02 by ADR-0019 (single internal MCP token with path-scope enforcement)
- Date: 2026-12-15
- Amends: ADR-0008 (two-surface UI), ADR-0012 (scoped MCP bundles and write guard), ADR-0013 (assessment read scope guard)

## Context

The two surfaces from ADR-0008 work, but the student wants the learning loop
inside the OpenClaw Control UI: quizzes, progress, and review approvals should
be managed by ATLAS in conversation. The study app should be only the library
and operations surface: sources and batch import, the wiki, a merged
dashboard/system page, and settings.

OpenClaw 2026.9.4 already ships the primitives needed for a chat-first loop:

- `ask_user` — a blocking structured question panel (1–3 questions, 2–4
  options each, optional multi-select, free-text "Other"). It is available only
  in the main session; spawned tutor subagents never receive it.
- `show_widget` — sandboxed inline HTML/SVG widgets, optionally pinned to the
  session dashboard.
- `progress_card` — a durable per-session task/status card.

All are denied in the current gateway config. The study MCP surface has no
`review_decide` tool and no quiz-attempt history tool; ATLAS has no `quiz_get`
access, and `quiz_get` exposes answer keys. Chat uploads do not reach the
ingestion pipeline, the chat path is cloud-bound, and ADR-0007 keeps FSRS out
of v1. Review today is the human approval queue, not spaced repetition.

## Decision

### Surfaces and navigation

Keep two surfaces with separate logins; do not build a unified shell, embed
chat in React, or depend on custom Control UI plugin UI in v1.

- **Control UI** (`/chat/atlas`) is the learning home. One stable ATLAS
  "Study" session holds quizzes, progress, and approvals. The six tutors remain
  invisible subagents behind ATLAS.
- **Study app** keeps four nav items: **Sources**, **Wiki**, **System**, and
  **Settings**. After login, land on `/wiki`. Add a prominent "Open ATLAS" link
  to the Control UI using the configured public origin logic from ADR-0018
  (loopback defaults for local development).
- **System** replaces both Dashboard and `/system`: health, model doctor,
  backups, audit, usage, quick links, and **Approvals** at
  `/system/approvals`. Delete the dashboard's static copy.
- **Remove** the standalone Dashboard (`/`), Quizzes (`/quizzes/*`), Progress
  (`/progress/*`), and Search (`/search`) pages. Old quiz/progress/dashboard
  URLs show a small "This lives in ATLAS chat" notice with a deep link. `/search`
  redirects to the merged Wiki search with its query preserved. `/review`
  redirects to `/system/approvals`.
- **Search** merges into the Wiki index: one box with results grouped into
  **Wiki pages** and **Source passages**. Keep URL state, server `<mark>`
  snippets, and citation links into the source viewer.
- Wiki pages, editing, manual "Draft concepts", approve/deprecate/revert,
  source viewer, replace/trash, restore, and permanent deletion, citation
  anchors, Settings, audit, and backups stay.

### Sources and batch import

- The study app remains the only ingestion path; chat never ingests files.
- A batch accepts multiple mixed PDF/DOCX/PPTX/image files. One tutor/course is
  the batch default; each file can override course and sensitivity in a
  pre-upload table. Auto-detect title and kind from filename/extension. Use a
  batch-default sensitivity and show a local-only warning when it is personal or
  restricted.
- Track per-file progress and isolate failures: one bad file does not cancel
  the batch. Allow retry of failed files.
- Detect duplicate content hashes and ask per file: **Skip** or **Add as new
  version**.
- **Archive is replaced by Trash.** Moving a document to Trash is reversible,
  applies to all its versions, cancels queued or running ingestion, and hides it
  from active Sources, search, Wiki, embeddings, and MCP. The generated wiki
  source page is withdrawn while preserving its Markdown and Git history, and
  existing citations remain readable in a read-only In Trash viewer. Restore
  recovers each version's prior lifecycle state, requeues incomplete ingestion,
  and republishes the wiki page with the same identity. Trash and Restore are
  audited.
- **Permanent source deletion** is offered per trashed document (no Empty Trash)
  after a consequences dialog. It purges all versions, source pages, chunks,
  embeddings, nullable batch links, its generated wiki page with a Git deletion
  commit, and content-addressed blobs only when no remaining source version or
  pending batch item references the same content. Deletion is blocked with a
  structured list of citing wiki pages when any other page's evidence references
  a version; the document's own generated page is excluded. Historical quiz
  attempts and review citations remain stored and render unavailable citations.
  Permanent deletion is audited.
- **Source metadata editing** updates title, course, kind, and sensitivity across
  all document versions without changing stored bytes, hash, format, or version.
  Trashed sources are read-only. Title/kind edits refresh the generated wiki
  source page in place. Course edits move the source to the new tutor grouping
  and move its generated wiki source page to the new course namespace, storing
  prior page ids and paths in frontmatter `aliases` so lookups, relative and
  wiki links, and old `/wiki/:pageId` URLs resolve or redirect to the moved page
  across index rebuilds, restarts, and repeated moves. Sensitivity changes
  require a local-only confirmation and explicit API acknowledgement; tightening
  withdraws the generated page and removes embeddings, while loosening
  republishes and queues embedding indexing. Local-only search behavior for
  sensitive sources is unchanged, and every successful edit is audited with
  actor and before/after values. Wiki synchronization failures fail closed with
  a `503` error and roll back the edit; embedding refresh failures are logged and
  queued for background backfill without losing the committed edit.
- After a batch completes, the batch API can return **"Ask ATLAS about these
  sources"** state with a `?draft=` deep link to the ATLAS session without
  pushing an unsolicited chat message. The redesigned Add sources dialog hides
  completed batches and does not render a completion link.

### Quizzes

- ATLAS orchestrates; the course tutor generates, persists, and grades through
  the internal MCP token on its own scoped endpoint. ATLAS infers the setup (course, concepts, count,
  difficulty, mode) and confirms in one line before generating; it asks only
  when ambiguous.
- Question modes in chat: multiple-choice through `ask_user`; numeric and
  short-answer in prose; code pasted in chat. Ask one question at a time.
- Persist the whole quiz before asking. If the run or `ask_user` wait times out,
  the student can resume the same quiz; grade once at the end through the
  tutor's `quiz_grade`.
- Code items are graded by `quiz_grade`, which runs the study sandbox and
  records the attempt. `sandbox_run` is for practice/dry runs only and does not
  record an attempt.
- Remove all study-app quiz pages. After grading, ATLAS gives a full per-item
  review in chat: score, correct/total, duration, submitted vs correct answer,
  rationale, citations, and mastery delta.
- Exam-critical quizzes remain `pending_review` until every item is approved.
  The chat approval flow (below) can approve them; the Approvals page remains
  the fallback.
- Give ATLAS a student-safe quiz view that omits `answer_key` and `rationale`
  while asking, keeping public `starter_code` visible. For an unapproved or
  `pending_review` quiz, `quiz_get` returns status metadata without items, and
  ATLAS `review_status` redacts `answer_key` and `rationale` from `quiz_item`
  proposal, proposed, and diff fields (the Approvals page remains the full
  view). Generation and grading
  stay tutor-only; answers must not be exposed to ATLAS or the student before
  submission.
- Persist durable progress through ATLAS-only `quiz_progress_save`, which
  merges submitted answers into `quiz_progress` without grading; tutors do not
  receive the save tool. `quiz_progress_get` is scoped to ATLAS across courses
  and to a tutor's own course.

### Progress

- Pin an interactive `show_widget` compact overview to the ATLAS session
  dashboard: per-course mastery bars, weak concepts, and suggested next.
  "Practice" buttons send a prompt to ATLAS to start a quiz on that concept.
- Regenerate/update the pinned widget after each graded quiz. It is a snapshot,
  not live data.
- Use `progress_card` only for quiz-in-progress status (for example, question
  3 of 10), never for academic mastery.
- Drill down on request through `progress_get` and `mastery_get`. Remove the
  progress pages; no separate archive page is added.

### Approvals and review

- Rename the human review queue **Approvals** and move it under System.
- Chat is the primary approval path: ATLAS reads the item through
  `review_status` (which includes proposal, current, proposed, diff, evidence,
  and audit), summarizes the proposal/evidence/diff, asks **Approve**,
  **Reject**, or **Request changes** through `ask_user`, and records the
  decision through a new `review_decide` MCP tool. Reject/request-changes
  require a reason. The tool reuses the existing decide logic, evidence gates,
  reason rules, and audit write.
- The Approvals page remains the full-diff fallback. Show a pending-count badge
  in System; ATLAS mentions pending items when asked about quizzes or progress.
  No unsolicited push or cron notification in v1.
- FSRS/spaced repetition remains deferred per ADR-0007. Active recall is
  weak-concept practice generated from `progress_get`.

### Gateway and MCP changes

- Enable `ask_user` and `progress_card` for ATLAS only; keep them denied for
  tutors (tutors also lack the main-session question tool by contract).
- Enable `show_widget` for ATLAS only by removing the `group:ui` deny and
  explicitly re-denying `browser`, `screen`, `dashboard`, `terminal`, `portal`,
  and the real canvas tool through `canvas*`. The bare `canvas` policy name is
  a shipped alias that expands to `show_widget`, so denying it would re-deny the
  widget tool.
- Add `review_decide` as an ATLAS-only MCP write tool. Tutors must not be able
  to decide review items, even through a borrowed prefix. The study service
  rejects non-ATLAS tokens and the scope guard treats it as an ATLAS-only write.
- Extend ATLAS read access to quizzes and attempts across courses: add
  `quiz_get` and a new `quiz_attempts` (quiz attempt history/detail) to ATLAS's
  own token bundle, matching `progress_get`/`mastery_get`. Tutors remain
  own-course. Add the student-safe view described above.
- Update the scope guard: assessment read tools include `quiz_get`,
  `quiz_attempts`, and `quiz_progress_get`; `review_decide` and
  `quiz_progress_save` are write tools restricted to ATLAS; add contract tests.
- Keep the study `atlas-sandbox` as the only code-exercise runner. Do not use
  OpenClaw's agent sandbox for grading: it sandboxes the agent's own
  shell/file tools, is currently off and denied here, and would require putting
  hidden tests and a Docker-capable backend in the agent's execution path.
- Do not rely on MCP Apps or custom plugin UI in v1.

### Session, auth, and boundaries

- Deep links open the stable `/chat/atlas` Study session. Progress and quiz
  state live in the study database, so a new session can still resume.
- Keep separate auth: study account for the study app, gateway token for the
  Control UI. Do not add SSO or embed the gateway token in URLs. Use a
  prominent link and session deep links.
- Chat remains cloud-bound. Personal/restricted sources stay local-only and
  excluded from MCP, so they cannot be quizzed or shown in chat progress. Keep
  the sensitivity boundary.

## Consequences

- The study app becomes a small library/ops surface; the learning loop lives in
  chat and ATLAS becomes the single conversational front door.
- Removing quiz/progress pages means ATLAS must be able to read quizzes and
  attempt history; `quiz_attempts` and ATLAS `quiz_get` access are required, not
  optional. Old attempts remain in the database.
- Chat approval needs a compact but sufficient evidence summary; complex or
  exam-critical items should link to the full Approvals page. The server remains
  the enforcement point for evidence and reason rules.
- ATLAS must not receive quiz answer keys in the asking path; a student-safe
  quiz view is required before shipping the quiz loop.
- The current 32k context / 4k output budget may be tight for full per-item
  reviews; raise the ATLAS model limits or summarize per item.
- `ask_user` defaults to a 15-minute (900-second) wait; set a longer timeout
  (for example 1800 seconds, within 30–3600) and rely on the persisted quiz to
  resume after a timeout or cancelled run.
- `show_widget` HTML is model-generated; use a fixed template and keep a
  markdown fallback. The pinned dashboard is a snapshot refreshed after each
  quiz.
- Batch import needs a batch API and worker orchestration; the current API
  accepts one file per request.
- The gateway config is immutable at runtime; changes require editing
  `docker/openclaw.json` and recreating the gateway, with config tests.
- Docs, glossary, operations, spec references, OpenClaw config tests, scope
  guard tests, MCP contract tests, Playwright flows, and the chat smoke/eval
  must stay in sync.

## Alternatives considered

- **Unified shell or embedded chat:** rejected; duplicates sessions/streaming
  and depends on experimental plugin APIs.
- **Direct per-course tutor chats with `ask_user`:** rejected; `ask_user` is
  main-session only, so structured quizzes require ATLAS in the main session.
- **OpenClaw agent sandbox for code quizzes:** rejected; it sandboxes agent
  shell/file tools, not hidden-test grading, and would widen the security
  surface. Keep the study runner from ADR-0014.
- **Keep quiz and progress pages:** rejected per the student; chat is the
  intended home.
- **Page-only approvals:** rejected; chat is primary with the page as fallback.
- **Build FSRS/spaced repetition now:** rejected; deferred by ADR-0007. Use
  weak-concept practice for active recall.
- **Auto-draft wiki pages after import:** rejected; keep the manual "Draft
  concepts" action.
- **Ingest chat uploads:** rejected; imports stay in the study app.
- **Auto-approve reviews:** rejected; breaks ADR-0006's tiered human review and
  exam-critical gate.
- **Use `progress_card` for mastery:** rejected; it is per-session task status,
  not academic mastery.
- **MCP Apps or custom plugin UI:** rejected for v1; the built-in `ask_user` and
  `show_widget` tools cover the loop.
