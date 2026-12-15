# Chat-first study loop

Status: ready-for-agent
Feature: chat-first-study-loop
Date: 2026-12-15

## Problem Statement

The student has to move between the study app and OpenClaw Control UI to learn.
Quizzes, progress views, review decisions, and search live in the study app,
while explanations and tutor conversation live in Control UI chat. That splits a
single study session across two surfaces: the student leaves chat to take a quiz
or check mastery, then returns to chat to ask about the result. Review is also
burdened by terminology that suggests spaced repetition, even though it is a
human approval queue.

Importing course material is also slow when several mixed files arrive together.
The student has to upload and tag each PDF, DOCX, PPTX, or image one at a time,
cannot see per-file progress or recover one failed file without restarting the
batch, and has no quick way to move from a completed import into a conversation
about the new material.

The student wants one place to learn and one place to manage the library. The
learning home should be ATLAS chat in the OpenClaw Control UI. The study app
should shrink to the library and operations surface: sources and batch import,
the wiki with search, one merged System page with Approvals, and settings.

## Solution

Make OpenClaw Control UI the learning home. The student talks to ATLAS in one
stable ATLAS "Study" session. ATLAS orchestrates quizzes through the course
tutors, asks one question at a time in chat, grades at the end, returns a full
per-item review with citations and mastery delta, and keeps an interactive
mastery overview pinned to the session dashboard. Approvals also happen in chat:
ATLAS summarizes the review item and asks the student to approve, reject, or
request changes; the Approvals page remains the full-diff fallback.

Shrink the study app to four navigation items: **Sources**, **Wiki**, **System**,
and **Settings**. Login lands on Wiki. A prominent "Open ATLAS" link opens the
Control UI Study session. Wiki becomes the only search surface, with results
grouped into Wiki pages and Source passages. System merges the old Dashboard and
System pages, includes health, model doctor, backups, audit, usage, quick links,
and a pending-approval badge, and hosts Approvals. The removed Dashboard, Quizzes,
Progress, and Search pages are gone; old URLs explain that the work moved to
ATLAS chat or redirect to the surviving destination.

Sources gains batch import for multiple mixed PDF, DOCX, PPTX, and image files.
The student chooses one default tutor/course for the batch, can override each
file's course and sensitivity, sees auto-detected titles and kinds, tracks
per-file progress, retries isolated failures, and handles duplicate content
hashes per file with Skip or Add as new version. After a batch completes, the
student can open a prefilled "Ask ATLAS about these sources" deep link.

The change keeps separate authentication for the study app and Control UI, keeps
the sensitivity boundary, keeps the study sandbox runner for code exercises,
and keeps Wiki drafting as a manual study-app action. FSRS and spaced repetition
remain out of scope; Approvals is the human approval queue, and active recall is
weak-concept practice in chat.

## User Stories

**Surfaces and navigation**

1. As the student, I want the study app to land on Wiki after login, so that I
   start from the library instead of a removed dashboard.
2. As the student, I want the study app navigation to show exactly Sources,
   Wiki, System, and Settings, so that the operational surface stays small and
   clear.
3. As the student, I want a prominent "Open ATLAS" link in the study app, so
   that I can move from the library to the learning home in one click.
4. As the student, I want the "Open ATLAS" link to follow the browser origin on
   both loopback and Tailscale, so that it works locally and remotely without
   configuration.
5. As the student, I want the study app and Control UI to keep separate logins,
   so that neither surface silently gains access to the other's credentials.
6. As the student, I want removed Dashboard, Quizzes, and Progress URLs to show
   a clear "This lives in ATLAS chat" notice with a deep link, so that old
   bookmarks do not become dead ends.
7. As the student, I want the old Search URL to redirect to Wiki while keeping
   my query, so that search still works from an old link.
8. As the student, I want the old Review URL to redirect to Approvals, so that
   the renamed queue is easy to find.
9. As the student, I want deep links to open the stable ATLAS "Study" session,
   so that quiz, progress, and approval work stays in one conversation.
10. As the student, I want the six course tutors to stay behind ATLAS as
    subagents, so that I have one student-facing chat surface.

**Sources and batch import**

11. As the student, I want to select multiple mixed PDF, DOCX, PPTX, and image
    files for one import batch, so that I do not upload course material one file
    at a time.
12. As the student, I want one tutor/course to be the batch default, so that
    most uploads need no per-file tagging.
13. As the student, I want to override the course and sensitivity for any
    individual file before upload, so that mixed or sensitive files are still
    handled correctly.
14. As the student, I want titles and document kinds auto-detected from each
    filename and extension, so that the pre-upload table is prefilled and
    editable.
15. As the student, I want a batch-default sensitivity with a clear local-only
    warning when personal or restricted material is selected, so that I know
    which files will never reach cloud providers or agents.
16. As the student, I want per-file progress in the batch, so that I can see
    which files are queued, converting, ready, or failed.
17. As the student, I want failures isolated to the affected file with a retry
    action, so that one bad file does not cancel the rest of the batch.
18. As the student, I want duplicate content hashes detected per file and a
    choice of Skip or Add as new version, so that I control whether repeated
    bytes create a new source version.
19. As the student, I want a completed batch to offer "Ask ATLAS about these
    sources" with a prefilled draft deep link, so that I can immediately discuss
    the new material without sending an automatic chat message.
20. As the student, I want batch import to stay in the study app, so that chat
    uploads are not mistaken for an ingestion path.
21. As the student, I want the existing source viewer, citation anchors,
    replace/archive flow, badges, filters, and local-only warnings to keep
    working, so that the source library remains trustworthy.
22. As the student, I want wiki pages not to be auto-drafted after import, so
    that concept drafting remains a deliberate study-app action.

**Wiki and merged search**

23. As the student, I want one search box in Wiki, so that I do not have to
    choose between a separate Search page and the wiki.
24. As the student, I want search results grouped into Wiki pages and Source
    passages, so that I can tell reviewed knowledge from raw evidence.
25. As the student, I want search filters, URL state, server-generated
    highlighted snippets, and citation links into the source viewer, so that
    search behavior stays shareable, accurate, and verifiable.
26. As the student, I want the standalone Search navigation item and page
    removed, so that Wiki is the single search surface.
27. As the student, I want Wiki browse, editing, manual Draft concepts,
    approve/deprecate/revert, and proposal creation to keep working, so that the
    knowledge base workflow is not disrupted.
28. As the student, I want wiki proposals to continue becoming review items, now
    visible in Approvals and chat, so that provenance and tiered review remain
    intact.

**Merged System and Approvals**

29. As the student, I want Dashboard and System merged into one System page with
    health, model doctor, backups, audit, usage, and quick links, so that
    operational status has one home.
30. As the student, I want the merged System page to show a pending-approval
    count badge, so that I can see outstanding approvals without a separate
    notification.
31. As the student, I want Approvals hosted under System, so that the renamed
    human review queue sits with the other operational pages.
32. As the student, I want the Approvals page to keep the tiered queue, evidence,
    and full diff view, so that complex review items remain fully inspectable as
    the page fallback.

**Quizzes in ATLAS chat**

33. As the student, I want to ask ATLAS for a quiz in chat, so that practice
    starts from the learning home.
34. As the student, I want ATLAS to infer the course, concepts, count,
    difficulty, and mode from context and mastery, and confirm the setup in one
    line before generating, so that quizzes match my intent without a long setup
    interview.
35. As the student, I want ATLAS to ask a clarifying question only when the
    course, concepts, or mode are genuinely ambiguous, so that simple requests
    stay fast.
36. As the student, I want the course tutor to generate, validate, and persist
    the whole quiz before questioning starts, so that the quiz exists durably
    before the first answer.
37. As the student, I want one question at a time in chat, so that quizzes feel
    like a conversation rather than a page switch.
38. As the student, I want multiple-choice (QCM) questions presented with the
    built-in structured question tool, so that choices are easy to answer
    reliably.
39. As the student, I want numeric and short-answer questions asked in prose, so
    that free-form work can be answered naturally.
40. As the student, I want to paste a fenced code answer in chat for code
    questions, so that code exercises use the same conversational flow.
41. As the student, I want ATLAS to receive a student-safe quiz view that omits
    answer keys while asking, so that answers cannot leak before submission.
42. As the student, I want to resume the same persisted quiz after a question
    timeout, cancelled turn, reload, or new session, so that a long quiz does
    not have to start over.
43. As the student, I want grading to happen once at the end through the tutor's
    grading path, so that partial answers do not update mastery prematurely.
44. As the student, I want code answers graded by the study sandbox runner
    through the tutor's quiz grading tool with hidden tests, so that code
    attempts are scored and recorded like other quiz modes.
45. As the student, I want the study sandbox tool to remain for practice/dry
    runs only, so that practice runs do not create fake attempts.
46. As the student, I want OpenClaw's agent sandbox not to be used for grading,
    so that hidden tests stay outside the agent's execution path.
47. As the student, I want a full per-item quiz review in chat after grading:
    score, correct/total, duration, submitted answer versus correct answer,
    rationale, citations, and mastery delta, so that I learn from every item.
48. As the student, I want existing quiz pages removed, including a read-only
    archive page, so that quiz history lives in chat.
49. As the student, I want exam-critical quizzes to remain pending human review
    until every item is approved, so that high-stakes practice keeps tiered
    review protection.
50. As the student, I want old attempts to remain in storage and be reachable
    through chat history tools, so that removing pages does not erase evidence.

**Progress in chat**

51. As the student, I want a pinned interactive compact mastery overview in the
    ATLAS Study session dashboard, so that I can see progress without leaving
    chat.
52. As the student, I want the widget to show per-course mastery bars, weak
    concepts, and a suggested next concept, so that I know what to practice
    next.
53. As the student, I want Practice buttons in the widget to send a prompt to
    ATLAS, so that I can start a targeted quiz from the overview.
54. As the student, I want the pinned widget to refresh after each graded quiz,
    so that it reflects the latest mastery snapshot.
55. As the student, I want the widget to use a fixed template with a markdown
    fallback, so that the progress view stays usable if inline widgets are
    unavailable or fail.
56. As the student, I want the session progress card to show quiz-in-progress
    status only, so that task progress is not confused with academic mastery.
57. As the student, I want to ask ATLAS for mastery detail and drill down through
    the progress and mastery tools, so that I can inspect one concept, its
    confidence, prerequisites, and supporting attempts.
58. As the student, I want progress pages removed, so that chat and the pinned
    widget are the only progress surfaces.
59. As the student, I want FSRS and spaced repetition to stay deferred, so that
    active recall remains weak-concept practice without the complexity of a
    scheduler.

**Approvals in chat**

60. As the student, I want ATLAS to read a pending item through the review tool
    and summarize the proposal, evidence, and diff before asking for a decision,
    so that I can decide without opening the study app.
61. As the student, I want ATLAS to ask Approve, Reject, or Request changes with
    the built-in structured question tool, so that chat approval is explicit and
    reliable.
62. As the student, I want Reject and Request changes to require a reason, so
    that review feedback is recorded.
63. As the student, I want ATLAS to record the decision through a dedicated
    approval tool that reuses the existing evidence gates, reason rules, and
    audit trail, so that chat approval is equivalent to page approval.
64. As the student, I want complex or exam-critical items to link to the full
    Approvals page when the chat summary is not enough, so that I can inspect the
    complete diff.
65. As the student, I want ATLAS to mention pending items when I ask about
    quizzes or progress, and the System page to show a pending badge, so that I
    stay aware without unsolicited push messages or a daily cron job.
66. As the student, I want Approvals clearly framed as human approval rather than
    spaced repetition, so that the queue name matches its purpose.

**Security, scope, and boundaries**

67. As the student, I want `ask_user`, `progress_card`, and `show_widget` enabled
    for ATLAS only, so that the chat-first UI tools are available where needed
    without exposing them to tutors.
68. As the student, I want ATLAS to enable inline widgets by removing the whole
    UI tool group while explicitly denying browser, screen, dashboard, terminal,
    portal, and the real canvas tool, so that only the intended widget
    capability opens.
69. As the student, I want ATLAS to keep shell, filesystem, gateway/config, web,
    memory, messaging, automation, and other host tools denied, so that the
    coordinator remains constrained.
70. As the student, I want tutors to keep the whole UI group, structured question
    tool, and progress card denied, so that only ATLAS drives student-facing
    study interactions.
71. As the student, I want ATLAS to read quizzes and attempt history across
    courses through scoped read tools, while generation and grading stay
    tutor-only, so that removed quiz pages do not break chat review.
72. As the student, I want the new approval decision tool restricted to ATLAS,
    with non-ATLAS calls rejected, so that a tutor cannot decide review items
    even through a borrowed prefix.
73. As the student, I want the scope guard and MCP token scope checks to cover
    every new read and write tool, so that tokens and prefixes remain a
    two-layer boundary.
74. As the student, I want personal and restricted sources to remain local-only
    and excluded from MCP, chat quizzes, and chat progress, so that the
    sensitivity boundary is unchanged by the redesign.
75. As the student, I want the stable ATLAS Study session to hold chat state while
    quiz, progress, and approval state lives in the study service, so that deep
    links and resumed sessions keep working.
76. As the student, I want the gateway token never embedded in a URL and no SSO
    added, so that the two surfaces keep separate authentication.
77. As the student, I want Settings, audit, backups, and existing source and
    wiki behavior to remain intact, so that the redesign does not regress
    operations.

## Implementation Decisions

- **Surface split:** OpenClaw Control UI is the learning home. The study app
  keeps exactly four navigation items: Sources, Wiki, System, and Settings. A
  prominent "Open ATLAS" link points at the stable ATLAS Study session and uses
  the existing loopback/Tailscale origin logic. Login lands on Wiki.
- **Removed routes:** The standalone Dashboard, Quizzes, Progress, and Search
  pages are removed. Old Dashboard, Quizzes, and Progress URLs show a "This lives
  in ATLAS chat" notice with a deep link. `/search` redirects to Wiki preserving
  the query. `/review` redirects to Approvals. Dead components, styles, and
  translation keys are removed rather than kept as unused fallbacks.
- **System merge:** Dashboard and System merge into one page containing health,
  model doctor, backups, audit, usage, and quick links. It shows a pending
  approval count badge and links to Approvals.
- **Approvals route:** The human review queue is renamed Approvals and lives
  under System. The page keeps tiered filtering and the full diff/evidence view
  as the fallback; `/review` redirects there.
- **Wiki search merge:** Wiki contains the only search box. One query returns
  results grouped into Wiki pages and Source passages, preserving filters, URL
  state, server-generated highlighted snippets, and citation links into the
  source viewer. The standalone Search page and navigation item are removed.
- **Batch import contract:** Sources accepts multiple mixed PDF, DOCX, PPTX, and
  image files in one batch. One tutor/course is the batch default with per-file
  course and sensitivity overrides in a pre-upload table. Title and pedagogical
  kind are auto-detected from filename/extension and remain editable. The batch
  has a default sensitivity and warns when personal or restricted material will
  stay local-only. Each file reports independent progress; failures are isolated
  and retryable without restarting the batch. Content-hash duplicates prompt per
  file with Skip or Add as new version. The batch requires new API and worker
  orchestration because the current import API handles one file per request.
- **Import completion:** The study app remains the only ingestion path. After a
  batch completes, Sources offers "Ask ATLAS about these sources" using a `?draft=`
  deep link to the stable ATLAS Study session. No automatic chat message is
  pushed. Wiki concept drafting remains manual.
- **Quiz orchestration:** ATLAS is the only student-facing chat agent. Tutors stay
  behind it as subagents. For a quiz, ATLAS infers course, concepts, count,
  difficulty, and mode from context and mastery, confirms the setup in one line,
  and asks only when ambiguous. The course tutor generates, validates, and
  persists the complete quiz before ATLAS asks the first question.
- **Quiz chat modes:** Multiple-choice (QCM) uses the built-in structured
  question tool. Numeric and short-answer questions are asked in prose. Code
  questions use a fenced code answer pasted in chat.
- **Student-safe quiz read:** ATLAS has read access to quizzes across courses,
  but the asking path must receive a student-safe quiz view that omits answer
  keys. Generation and grading remain tutor-only, and no answer key reaches
  ATLAS before the student submits.
- **Persistence and resume:** The whole quiz is persisted before asking. ATLAS
  asks one question at a time, grades once at the end through the tutor's grading
  path, and can resume the same quiz after a question timeout, cancelled turn,
  reload, or new session. Attempt and mastery updates happen only at final
  grading.
- **Code grading:** Code items are graded through the tutor's quiz grading tool,
  which runs the existing study sandbox runner against registered exercises with
  hidden tests and records the attempt. The practice sandbox tool remains for
  dry runs only and does not record attempts. OpenClaw's agent sandbox is not
  used for code grading; it sandboxes agent shell/file tools, not hidden-test
  grading, and is disabled here.
- **Quiz result and history:** After grading, ATLAS shows a full per-item review
  in chat with score, correct/total, duration, submitted answer versus correct
  answer, rationale, citations, and mastery delta. Existing attempts stay in the
  database. ATLAS gets a quiz-attempt history/detail read tool, and quiz pages
  (including a read-only archive page) are removed.
- **Exam-critical quizzes:** Exam-critical quizzes remain pending human review
  until every item is approved. Chat approval can approve them through the
  normal approval flow; the Approvals page remains the fallback.
- **Progress widget:** ATLAS pins an interactive compact mastery overview to the
  Study session dashboard using the inline widget tool. It shows per-course
  mastery bars, weak concepts, a suggested next concept, and Practice buttons
  that send a prompt to ATLAS to start a targeted quiz. ATLAS refreshes the widget
  after each graded quiz. Use a fixed widget template and a markdown fallback.
- **Progress card:** The session progress card is used only for quiz-in-progress
  status such as question 3 of 10, never for academic mastery.
- **Progress drill-down:** ATLAS reads detailed progress and mastery through the
  existing progress and mastery read tools. Progress pages are removed, with no
  replacement archive page.
- **Approvals in chat:** ATLAS reads the review item through the existing review
  status tool, summarizes the proposal/evidence/diff, asks Approve, Reject, or
  Request changes with the built-in structured question tool, and records the
  decision through a new approval decision tool. Reject and Request changes
  require a reason. The tool reuses the existing decision logic, evidence gates,
  reason rules, and audit write. Complex or exam-critical items link to the full
  Approvals page.
- **Approval awareness:** System shows a pending-approval badge, and ATLAS
  mentions pending items when asked about quizzes or progress. There is no
  unsolicited push or daily cron notification.
- **Approvals versus FSRS:** Approvals is the human review queue, not spaced
  repetition. FSRS remains deferred; active recall is weak-concept practice in
  chat from the mastery overview.
- **Gateway tool policy:** Enable `ask_user`, `progress_card`, and `show_widget`
  for ATLAS only. For ATLAS, remove the whole UI tool group and explicitly deny
  browser, screen, dashboard, terminal, portal, and the real canvas tool via
  `canvas*`; the bare `canvas` name is a shipped alias for `show_widget` in
  OpenClaw 2026.9.4, so denying it would re-deny the widget tool. Remove the
  progress card and compatibility-alias denies so the intended tools become
  available. Tutors keep the whole UI group, `ask_user`, and `progress_card`
  denied. All agents keep shell, filesystem, gateway/config, web, memory,
  messaging, automation, and other host tools denied.
- **MCP additions:** Add an approval decision tool restricted to ATLAS and
  audited through the existing decision path. Extend ATLAS quiz read access to
  cross-course reads and add a quiz-attempts read tool for history/detail. Extend
  the scope guard and contract tests for the new read and write tools. Tutors
  remain own-course for assessments; generation, grading, and exercise runs stay
  tutor-only.
- **Session and auth:** Deep links open the stable ATLAS "Study" session. Keep
  separate logins for the study app and Control UI, keep the gateway token out of
  URLs, and do not add SSO or embed chat in the study app. The study database
  holds quiz, progress, and approval state so a fresh session can still resume.
- **Sensitivity boundary:** Chat remains cloud-bound. Personal and restricted
  sources stay local-only and excluded from MCP results, so they cannot appear in
  chat quizzes or chat progress.
- **Preserved behavior:** Keep the source viewer, citation anchors,
  replace/archive, wiki page actions, manual Draft concepts, Settings, audit,
  backups, existing i18n, and the study sandbox runner. Do not build MCP Apps or
  custom Control UI plugin UI in v1.

## Testing Decisions

A good test asserts externally observable behavior at the highest useful seam.
It should not lock down private helpers, SQL text, prompt wording, or component
internals. Prefer existing seams over new harnesses. Browser tests should use
stable test IDs where copy is language-sensitive.

- **Study service HTTP API and MCP contract seam:** Extend the existing HTTP API
  and Streamable HTTP MCP tests that run against real PostgreSQL with a fake
  9Router and scoped MCP tokens. Cover batch import API and worker orchestration,
  mixed formats, per-file overrides, isolated failures and retries, duplicate
  hash outcomes, course/sensitivity enforcement, and completion metadata.
  Cover approval decision scope, reason rules, evidence gates, and audit;
  ATLAS quiz and attempt reads; tutor own-course restrictions; and the
  student-safe quiz view omitting answer keys on the asking path.
- **Existing test patterns to reuse:** The study service contract tests, MCP
  contract/scope tests, quiz-progress tests, approval tests, source ingestion
  and job worker tests, and Playwright browser suite in the repository already
  provide the fake-router, real-database, scoped-token, and disposable-server
  patterns. Add tests to those seams rather than introducing a new test harness.
- **Playwright browser seam:** Extend the existing browser suite against the
  built SPA and disposable server for the four-item navigation, `/wiki` landing,
  the Open ATLAS link with loopback and Tailscale-style origins, removed-route
  notices and redirects, unified System with health/model doctor/backups/audit/
  usage and the pending badge, Approvals page fallback, Wiki search grouping and
  URL state, batch import pre-upload table and per-file states, duplicate prompt,
  failure retry, the "Ask ATLAS about these sources" `?draft=` link, and existing
  source viewer/wiki/settings flows.
- **OpenClaw config and scope-guard seam:** Extend the existing OpenClaw config
  contract tests to assert the effective deny lists for ATLAS and every tutor,
  including the ATLAS-only UI tools and explicit re-denies after removing the UI
  group. Extend the scope-guard runtime tests to cover the approval decision tool
  and new assessment read tools, including ATLAS-only and unknown-agent
  fail-closed behavior.
- **Gateway smoke and chat evaluation seam:** Extend the existing delegation
  smoke/evaluation path to cover the ATLAS quiz flow: setup confirmation, tutor
  generation, one-question-at-a-time asking, timeout resume, single final
  grading, full per-item review with citations and mastery delta, code grading
  through the study sandbox, pinned progress widget refresh, and chat approval
  with the Approvals page fallback. Keep chat behavior surfaced through the
  gateway smoke/eval rather than duplicating Control UI internals.
- **Manual remote checks:** Verify loopback and Tailscale origins for the Open
  ATLAS link and draft deep links, a mixed-format batch with one failure and one
  duplicate, moved-route notices, Wiki search groups, chat approval plus page
  fallback, quiz resume, and widget refresh.

## Out of Scope

- FSRS scheduling, spaced-repetition UI, or reinterpreting Approvals as a
  scheduler; only the deferred schema/feature flag remains.
- A unified shell, embedded chat inside the study app, or SSO between the study
  app and Control UI.
- MCP Apps or custom OpenClaw Control UI plugin UI.
- Using OpenClaw's agent sandbox for code-exercise grading; the study sandbox
  remains the only code runner.
- Chat upload ingestion; the study app remains the only intake.
- Automatic wiki concept drafting after import, unsolicited chat push messages,
  or daily cron notifications.
- Read-only quiz or progress archive pages in the study app.
- Changing the six-course topology, tutor identities, model gateway, or the
  core source conversion and wiki provenance systems beyond the batch import
  orchestration and surface changes above.

## Further Notes

- **Amends existing decisions:** This spec follows ADR-0015, which amends the
  two-surface UI decision and the assessment read-scope guard. It keeps the
  existing sandbox runner decision, the deferred-FSRS decision, the tiered-review
  decision, and the per-scope MCP token isolation model.
- **Context and output budget risk:** The current conservative model budgets may
  be tight for full per-item quiz reviews. Either raise the ATLAS model limits
  when selected models support them or structure per-item review output to stay
  within budget without dropping citations, rationales, or mastery delta.
- **Question timeout risk:** The structured question tool defaults to a
  15-minute wait. Set a longer timeout up to the supported maximum for quizzes and
  rely on the persisted quiz to resume after any timeout or cancelled turn.
- **Widget risk:** Inline widget HTML is model-generated. Use a fixed compact
  template, keep a markdown fallback, and treat the pinned dashboard as a
  snapshot refreshed after each graded quiz rather than live data.
- **Approval summary risk:** Chat approval needs enough evidence and diff detail
  to be safe but must stay compact. Complex or exam-critical items should link to
  the Approvals page, while the server remains the enforcement point for evidence
  gates and reason rules.
- **Long session risk:** One stable Study session can grow long over time. Quiz,
  progress, and approval state lives in the study database, so a new session can
  still resume or reconstruct the current state.
- **Batch import risk:** The current source upload API is single-file. Batch
  import requires server-side batch tracking and worker orchestration rather
  than frontend-only parallel uploads, so that per-file progress, isolated
  failures, retries, and duplicate choices remain reliable across reloads.
- **Triage:** Ready for agent breakdown into tracer-bullet implementation
  tickets.
