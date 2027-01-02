# GLOSSARY

Shared vocabulary for ATLAS. Use these terms consistently in issues, ADRs, code,
tests, and UI copy. Where a term has a stable identifier, that identifier — not a
display label — is the canonical key.

## Roles and surfaces

**ATLAS** — The Study Manager agent. The single student-facing chat agent in
the Control UI. Reads all courses, writes only cross-course syntheses, sees all
progress and review items, and delegates tutoring work to the course tutors.

**Study service** — The Python/FastAPI application in `src/atlas/`. It owns
domain state and policy: sources, chunks, wiki index, review, quizzes, mastery,
jobs, and audit. Agents reach it through MCP, never through direct database
access.

**Study app** — The React application served by the study service at
`http://127.0.0.1:8000`. The library and operations surface: **Sources**
(including batch import), **Wiki** (including search), the merged **System**
page with **Approvals**, and **Settings**. Login lands on Wiki. English by
default, with a per-account French option.

**Control UI** — The OpenClaw Control UI at `http://127.0.0.1:18789`. The
learning home and chat surface. The single student-facing ATLAS chat holds
quizzes, progress, and approvals; tutors stay behind ATLAS as subagents. Not
reimplemented inside the study app.

**Study session** — The stable ATLAS chat session in the Control UI. Deep links
from the study app open this session. Quiz, progress, and approval state lives
in the study database, so a timeout, reload, or new session can still resume
the work.

**Two surfaces** — The deliberate split between OpenClaw Control UI (the
learning home: ATLAS chat, quizzes, progress, approvals) and the study app (the
library and operations surface: Sources, Wiki, System, Settings). Citations move
from chat into the source viewer; "Open ATLAS" moves from the study app into
chat. The two surfaces keep separate logins and are not embedded in one
another.

**Course** — One of six curriculum areas, identified by a stable code and
localized display titles. The code is used for scopes, wiki namespaces, and
citations; titles are presentation only.

| Code | French title | English title | Tutor |
|---|---|---|---|
| `ada` | Programmation Python & Structures de Données | Python Programming & Data Structures | ADA |
| `euler` | Mathématiques Appliquées à l'IA | Applied Mathematics for AI | EULER |
| `turing` | Fondements de l'IA et du Machine Learning | Foundations of AI and Machine Learning | TURING |
| `codd` | Bases de Données SQL & NoSQL | SQL & NoSQL Databases | CODD |
| `shannon` | Compétence Numérique & Culture IA | Digital Literacy & AI Culture | SHANNON |
| `berners` | Développement Web & API REST Hybride | Web Development & Hybrid REST APIs | BERNERS |

**Tutor** — One of six course agents (ADA, EULER, TURING, CODD, SHANNON,
BERNERS). Reads all courses, writes only its own course, and owns that course's
quizzes and progress.

**Scope** — One of seven authorization boundaries: `atlas` plus the six course
codes. Each scope has its own `/mcp/{scope}` endpoint and write rules; one
internal MCP bearer token covers every scope, and the path scope is the effective
scope.

## Knowledge and provenance

**Source** — An immutable uploaded artifact (slides, TD, exam, external
reference, or student note) with course, pedagogical kind, sensitivity, media
type, SHA-256 content hash, derived format, and version. A changed file creates a
new version; old versions remain readable for citations. A document and all its
versions share one reversible **Trash** state and one set of editable metadata.

**Trash** — The document-level, reversible removal state for a source. Moving a
document to Trash cancels queued or running ingestion for all versions and hides
it from active Source listings, source search and retrieval, Wiki
browse/search/embeddings, and MCP source and assessment reads. Its generated
wiki source page is `withdrawn` while its Markdown and Git history stay intact.
Source detail and page endpoints still resolve so existing citations open a
read-only **In Trash** viewer. There is no Empty Trash; each document must be
deleted individually.

**Restore** — The action that clears a document's shared Trash state, returns each
version to its prior lifecycle state, requeues incomplete or failed ingestion,
republishes the generated wiki source page with the same identity, and restores
active visibility and indexes. Trash and Restore are audited.

**Delete permanently** — The per-item purge action available only on trashed
documents. A consequences dialog names the source, all versions, stored file,
extracted pages, embeddings, and generated wiki source page before confirmation.
Purging removes every version, extracted page, chunk, embedding, nullable batch
reference, and the generated wiki source page's Markdown, index rows, and Git
deletion commit; it cancels outstanding jobs and deletes content-addressed stored
blobs only when no remaining source version or pending batch item references the
same content. Purge is blocked with a structured list of citing wiki pages when
another wiki page's evidence references any document version (the document's own
generated page is excluded), and retry succeeds after those citations are
removed. Historical quiz attempts and review citations remain stored and resolve
unavailable. Purge is audited and available per item only.

**Source metadata** — The editable classification shown and changed in the
**Edit metadata** dialog on active source cards and the source viewer, backed by
`PATCH /api/sources/{id}`. It changes `title`, `course`, `kind`, and
`sensitivity` across every version of the document without
touching stored bytes, SHA-256 hash, media format, or version number. Trashed
sources are read-only and reject edits. Invalid title, course, kind, and
sensitivity values use explicit `source.invalid_*` diagnostic codes, while
malformed payload shapes use the standard `validation_error`; successful changes
are audited with actor and before/after values. Title and kind edits refresh the
generated **Wiki source page**, evidence, and badges in place with stable page
identity. A course edit moves the source to the new tutor's section and moves its
generated wiki source page to the new course namespace, preserving creation time,
status, evidence, and Git history (`--follow`); prior page ids and paths are
stored as **Wiki page aliases** so old links, lookups, and `/wiki/:pageId` URLs
redirect to the moved page. Sensitivity edits require a local-only confirmation
in the UI and `sensitivity_acknowledged: true` in the request: tightening to
`personal` or `restricted` withdraws the generated page in place and removes
embeddings while preserving owner-local full-text search, and loosening to
`course` republishes the page and queues embedding indexing. Wiki
synchronization failures fail closed with `503 source.metadata_sync_failed` and
roll back the edit; embedding refresh failures are logged and queued for
background backfill without losing the committed edit.

**Source batch** — One durable multi-file import request grouping per-file
**batch items** under a default course and sensitivity. It survives reloads and
derives completion from the items' linked sources and ingest jobs, including
scheduled retries. The batch API can return a `?draft=` deep link into the
ATLAS Study session without sending a chat message; the Add sources dialog
hides completed batches and does not render a completion link.

**Batch item** — One file row in a source batch: filename, editable title, kind,
course, and sensitivity, content hash, validation or ingestion error, duplicate
metadata, and an optional linked **Source** and ingest job. Its `state` is
`queued`, `converting`, `ready`, `failed`, `superseded`, `trashed`, `duplicate`,
or `skipped` (source `processing` maps to `converting`); invalid rows stay
failed on the row without failing the batch, and content-hash duplicates stay
`duplicate` until resolved per file as **Skip** or **Add as new version**.

**Pedagogical kind** — The document's role: `slides`, `td`, `exam`, `external`,
or `notes`. The upload form labels it “Document type.” It is not the file format.

**Format** — The presentation format derived from a source's media type: `pdf`,
`docx`, `pptx`, `image`, or `other`. It is shown as a badge and used as a filter;
it is never a user-editable upload field and is not stored as a column.

**Source page** — One page of a source after conversion, with engine, extracted
text/Markdown, quality score, page number, and bounding boxes.

**Chunk** — The retrieval unit derived from a source page, at most ~800 tokens
with ~100 tokens of overlap. Carries page/bbox, French and English full-text
vectors, and optionally an embedding.

**Evidence** — A citation record linking a wiki claim or quiz item to a source,
page, quote, and bounding box.

**Citation** — The user-facing resolution of evidence: source ID, page, quote,
bbox, and a deep link into the source viewer. A citation that cannot resolve is
a lint failure.

**Wiki page** — A Markdown file with YAML frontmatter conforming to
`atlas/wiki/v1`. One page per concept, source, synthesis, report, or note. The
wiki is the source of truth; PostgreSQL indexes it.

**Wiki source page** — The auto-approved `source` wiki page generated for an
ingested `course`-sensitivity document. It carries a near-verbatim page-by-page
extract and evidence records pointing at the exact converted page and bounding
box. It is withdrawn with stable identity when the source moves to Trash or is
tightened to `personal` or `restricted` sensitivity, and republished when
restored or loosened back to `course`. Changing the source's course moves the
page into the new course namespace while preserving its evidence, history, and
identity semantics, and records prior ids and paths as **Wiki page aliases**. It
is distinct from a converted **Source page**.

**Wiki page alias** — A prior page id or repo-relative path stored in a page's
optional `aliases` frontmatter list. Course moves append the moved source page's
previous id and path to `aliases`, retaining earlier aliases on repeated moves
and removing the new current id/path if a move returns to an earlier namespace.
Wiki lookup resolves alias ids and paths to the current page; relative and wiki
links and old `/wiki/:pageId` URLs resolve or redirect to it, and aliases survive
wiki index rebuilds and restarts because they live in committed Markdown.

**Wiki page deletion** — The study-app-only operation that deletes a wiki page of
type `note`, `concept`, `synthesis`, or `report` after an impact preview lists
incoming links and pending review items. Generated source pages cannot be
deleted from the wiki and follow their source. Confirming removes the Markdown
file and index rows (links, evidence, embeddings, concepts), withdraws pending
review items, commits the deletion to Git with actor metadata, and writes a
`wiki.page.delete` audit row visible through System. Incoming links in other
pages remain in Markdown and render as “Page deleted”. Git history is the only
recovery path; there is no Wiki Trash or undo UI.

**Wiki index** — The database mirror of wiki frontmatter and links (page ID,
course, type, title, origin, AI-generated flag, status, path, content hash). It
is rebuildable from committed Markdown.

**Origin** — Where knowledge comes from: `official`, `external`, `student`,
`ai`, or `mixed`. Independent of who wrote the page.

**AI-generated** — Whether page text was written by a model. Independent of
origin and status.

**Status** — Review state: `draft`, `approved`, `deprecated`, or `withdrawn`
(reserved for generated source pages whose source document is in Trash or has
`personal`/`restricted` sensitivity, hidden from Wiki browse, search,
embeddings, and lint until restored or loosened to `course`).

**Provenance** — The combination of origin, AI-generated flag, status, evidence,
and review history shown on every knowledge artifact.

**Review item** — A queued human decision on a wiki page, quiz item, short
answer grade, or exam simulation, with tier `normal` or `exam-critical`. Its
status moves through `pending`, `approved`, `rejected`, or
`changes_requested`; deleting the target wiki page closes pending items as
`withdrawn`. The reviewer, decision, timestamp, and reason are recorded, and
withdrawn items cannot be decided.

**Approvals** — The human approval queue, renamed from Review and placed under
System at `/system/approvals`. Chat is the primary path: ATLAS summarizes the
item through `review_status`, asks **Approve**, **Reject**, or **Request
changes** with `ask_user`, and records the decision through the ATLAS-only
`review_decide`. Reject and Request changes need a reason, and the evidence gate
applies exactly as on the page. The Approvals page remains the full-diff
fallback. It is human approval, not spaced repetition.

**Tiered review** — Auto-approved source pages and validated practice quizzes;
normal review for AI-written concept and synthesis pages, plus low-confidence
short-answer grades; exam-critical review for exam simulations, pages marked
`exam_critical` in frontmatter, exam-critical claims, and low-confidence grades
on exam-critical quizzes. AI-written knowledge pages require at least one valid
evidence record; exam-critical approval requires at least one official or
external evidence record.

**Audit record** — An append-only row recording the actor, action, target,
timestamp, and relevant details for review submissions and decisions, source
lifecycle operations (`source.trash`, `source.restore`, `source.purge`, and
`source.metadata_update`), and wiki page deletion (`wiki.page.delete`).

**Sensitivity** — Content handling class: `course` may go to cloud providers;
`personal` and `restricted` stay local and never enter embeddings, agent
prompts, or MCP retrieval.

## Language and diagnostics

**UI language** — The account's interface language: `en` by default, `fr`
optional. Stored in `users.language` and switched on `/settings`. It controls
chrome, dates, course titles, status and stage labels, and diagnostics, but never
source text, quotes, filenames, user-entered source titles, or citation snippets.

**Request language** — The language of the student's latest message. Generated
content and agent replies follow it, falling back to the UI language when the
request is ambiguous; quoted evidence and technical terms keep their original
language.

**Diagnostic code** — A stable backend code plus parameters and an English
fallback message used for API errors, health details, and doctor summaries. The
frontend translates the code from its catalogs and falls back to the message. Job
stages are stored as diagnostic-style codes; raw exception text stays technical.

## Retrieval and models

**Hybrid retrieval** — The combination of PostgreSQL full-text search (`french`
and `english` configurations) with pgvector cosine similarity. Results are fused
with reciprocal rank fusion (RRF), then boosted for approved status, official or
external evidence, exam relevance, and recency.

**Degraded search** — Full-text-only search when embeddings are unavailable. The
result explicitly says it is degraded; there is no silent model fallback.

**Embedding cache** — Embeddings keyed by chunk content hash, so re-indexing
unchanged text does not call the provider again.

**9Router** — The sole model and embedding gateway at
`http://127.0.0.1:20128`, reached inside Compose at `http://router:20128/v1`.
It owns provider credentials and OpenAI-compatible routing. Its dashboard and
management UI are optionally public at `https://9router.<base>` through the
Caddy edge; public model API paths (`/v1*`, `/api/v1*`, `/v1beta*`,
`/api/v1beta*`, `/responses`, `/codex*`, and `/systemone`) return 404. There is
no second router or fallback endpoint.

**Model doctor** — The CLI and `/system` check that verifies 9Router chat, tool
calling, JSON output, embeddings, and embedding dimension before ingestion is
enabled.

**MCP** — Model Context Protocol over Streamable HTTP at `/mcp/{scope}`. The
stable boundary between OpenClaw agents and the study service.

**MCP token** — The single owner/internal bearer token stored hashed at rest. It
is accepted on every `/mcp/{scope}` path, where the path scope remains the
effective scope for writes and assessments; legacy per-scope token rows remain
accepted. Issue, rotate, or revoke it from the operator CLI or the owner-only
Settings section, and put the plaintext in `ATLAS_MCP_TOKEN` for the gateway.

**Scope guard** — The gateway `before_tool_call` hook that allows cross-course
wiki and source reads but blocks writes and assessment reads (`quiz_get`,
`quiz_attempts`, `quiz_progress_get`, `progress_get`, `mastery_get`,
`review_status`) when the MCP prefix does not match the calling agent.
`review_decide` and `quiz_progress_save` are ATLAS-only, so the guard blocks
them for every non-ATLAS agent even through that agent's own prefix, and an
unknown agent fails closed. The study service still enforces the effective path
scope on every write and assessment read, and rejects `review_decide` and
`quiz_progress_save` on non-ATLAS paths; because the single internal token no
longer identifies the calling agent, the scope guard is the agent-identity
boundary that prevents borrowing another prefix.

**Golden set** — Twenty ADA questions with reference answers and citations. A
manual evaluation harness for model or prompt changes, not a pass/fail CI test.

**Golden run** — One saved execution of the golden set with answers, citations,
tool calls, latency, scores, and run metadata. Runs live under
`evals/ada/runs/` and are compared by hand.

**Reference answer** — The reviewed ideal answer shown to the student and
reported alongside each golden-run answer. Scoring uses the question's key
points, not the reference answer text.

**Key point** — One fact that a golden-set answer must contain to count as
correct. A key point matches when any listed literal phrase appears after
folding accents, case, punctuation, and whitespace.

## Assessment and learning

**Attempt** — One student submission to a generated quiz, with per-item
answers, scores, feedback, rationale, citations, mastery deltas, duration, and
item/concept IDs. The stored attempt is a self-contained snapshot (`course`,
`quiz_title`, `tier`, `difficulty`, `quiz_provenance`) so history and detail
remain readable through `quiz_attempts` after the quiz is removed. ATLAS reads
attempts across courses; a tutor reads only its own course.

**Student-safe quiz view** — The quiz payload ATLAS receives while asking
questions, with each item's `answer_key` and `rationale` withheld and public
`starter_code` kept. ATLAS uses this view through `quiz_get`,
`quiz_progress_get`, and `quiz_progress_save`; a tutor sees full detail only
for its own course through `quiz_get`, progress reads return the safe view, and
cross-course tutor reads return `mcp.forbidden_scope`. Generation and grading
remain tutor-only; no answer key reaches the asking path before the student
submits, unapproved `quiz_get` results omit items, and ATLAS `review_status`
redacts `answer_key` and `rationale` from `quiz_item` proposals, proposed
payloads, and diffs (the Approvals page remains the full view).

**Quiz progress** — Durable in-progress quiz state stored per quiz and student:
`current_item_id`, submitted answers, `started_at`, and `updated_at`. ATLAS
saves it with `quiz_progress_save` after each answer (merging new answers into
the persisted list) and resumes with `quiz_progress_get` after a timeout,
cancelled turn, reload, or new session. `quiz_progress_save` is ATLAS-only;
`quiz_progress_get` is readable by ATLAS across courses and by a tutor for its
own course. Saving validates answers without grading, recording an attempt, or
touching mastery. Pending-review, exam-critical unapproved, and otherwise
unready quizzes are blocked until every item is approved.

**Rubric** — The ordered criteria attached to a short-answer item. Each
criterion has an ID, a label, a description, and a weight used to compute the
item score.

**Judge** — The model that scores a short-answer response against its rubric
and returns criterion-level feedback, citations, and a confidence value.
Grades below the confidence threshold become provisional: they enter Approvals
as a `short_answer_grade` review item, leave mastery unchanged until approved,
and ATLAS explains that state in chat.

**Code exercise** — A registered Python exercise with a stable exercise ID, a
public prompt and starter code, and hidden pytest tests baked into the sandbox
image. Students submit source code; the hidden tests decide pass or fail.

**Exercise registry** — The study-side allowlist of code exercises
(`src/atlas/code_exercises.py`). A quiz item stores only the exercise ID,
function name, and starter code; the runner independently checks the same ID
against the exercise directories in the sandbox image. Removing an exercise
fails closed.

**Sandbox runner** — The dedicated `sandbox` service. It is the only Atlas
process with the Docker socket and the only caller allowed to start an exercise
container. It accepts one registered exercise ID plus student code and returns
only a status, short feedback, test counts, and a duration.

**Sandbox result** — The sanitized outcome of a code submission: `passed`,
`failed`, `timeout`, `violation`, `syntax_error`, or `error`, with test counts
and non-leaking feedback. Raw pytest output and hidden test source never leave
the runner. Quiz code grading records an attempt through `quiz_grade`; the
practice `sandbox_run` tool remains a dry run that creates no attempt and never
changes mastery. The OpenClaw agent sandbox is never used for grading.

**Mastery** — A Beta posterior per concept derived from quiz evidence, with
confidence and a `weak` (< 0.4), `developing` (0.4–0.7), or `strong` (> 0.7)
band. Decays toward the prior with a 30-day half-life.

**Mastery band** — The display bucket derived from the posterior mean: `weak`
below 0.4, `developing` from 0.4 through 0.7, and `strong` above 0.7.

**Confidence** — The complement of posterior variance relative to the `Beta(2, 2)`
prior variance. It is zero at the prior and approaches one as evidence
accumulates; it never overrides the mastery band.

**Prerequisite edge** — A directed link declared by a concept page's
`prerequisites` frontmatter. Progress views display the edge and the
prerequisite's own estimate, but mastery is never propagated along it.

**Progress dashboard** — The interactive compact mastery overview pinned with
`show_widget` to the ATLAS Study session dashboard: per-course mastery bars,
weak concepts, suggested next, and Practice buttons that send a prompt to
ATLAS. It refreshes after each graded quiz; drill-down uses `progress_get` and
`mastery_get`. There is no `/progress` page.

**Feature flag** — A code-level configuration switch for an unfinished
capability. FSRS scheduling is prepared behind a flag but has no v1 UI. It is not
a user-editable runtime setting.

**FSRS** — Free Spaced Repetition Scheduler. Deferred; only its schema hooks are
prepared in v1.

## Runtime and operations

**Caddy edge** — The opt-in `caddy` service in `compose.yaml` (or an existing
central Caddy importing `docker/caddy/sites.caddy` on a shared VPS) that
publishes TCP 80/443, obtains per-host Let's Encrypt HTTP-01 certificates, and
proxies only the exact `study.<base>`, `mcp.<base>`, `auth.<base>`,
`ctrl.<base>`, `sandbox.<base>`, and `9router.<base>` routes. The 9Router host
serves the dashboard and management login/API but blocks model API paths with
404. The edge stores certificates and state in the `caddy-data` and
`caddy-config` volumes, adds HSTS and security headers, strips spoofed
forwarding headers, and applies edge rate limits; unknown hosts and paths return
404. The standalone `Caddyfile` keeps global options and catch-all 404s while
`docker/caddy/sites.caddy` holds only the import-safe snippets and exact Atlas
sites, so an existing central Caddy on ports 80/443 can host the same Atlas
hosts without starting the Atlas `caddy` service.

**DuckDNS base** — The bare hostname in `ATLAS_DUCKDNS_BASE`, such as
`atlas-demo.duckdns.org`, whose IPv4 A record points at the VPS. The six public
subdomains (`study`, `mcp`, `auth`, `ctrl`, `sandbox`, and `9router`) use that
base; leaving it blank or setting `localhost` keeps the loopback-only local
stack.

**Public origin** — An exact `http(s)` origin configured or derived for a
public deployment: `ATLAS_PUBLIC_BASE_URL` (`https://study.<base>`),
`ATLAS_MCP_ORIGIN` (`https://mcp.<base>`), `ATLAS_AUTH_ORIGIN`
(`https://auth.<base>`), `ATLAS_CONTROL_UI_ORIGIN` (`https://ctrl.<base>`), or
`ATLAS_SANDBOX_ORIGIN` (`https://sandbox.<base>`). Blank values derive from
`ATLAS_DUCKDNS_BASE`, and non-empty overrides are validated as exact origins
without paths, queries, or credentials.

**Friend MCP endpoint** — The public read-only MCP boundary under
`https://mcp.<base>.duckdns.org/mcp`. It uses friend credentials scoped to
explicit courses and exposes only course-content reads; internal owner
`/mcp/{scope}` endpoints stay inside the Docker network and are blocked at the
public Study host.

**Friend API key** — An owner-issued, named, read-only friend credential with
explicit course scopes and optional expiry. Only its hash is stored at rest,
the plaintext is shown once, it can be narrowed or revoked immediately, and it
can authorize an OAuth client through the consent page.

**OAuth authorization server** — The built-in OAuth 2.1 authorization server on
`https://auth.<base>.duckdns.org`, with metadata at
`/.well-known/oauth-authorization-server` and
`/.well-known/openid-configuration` and the exact flow endpoints `/authorize`,
`/consent`, `/token`, and `/register`. It requires PKCE S256 and
lets a friend paste a friend API key on the consent page to authorize a client.

**Gateway** — The OpenClaw Gateway container, exposed on the loopback hosts
`127.0.0.1:18789` (Control UI) and `127.0.0.1:18790` (widget sandbox), and
optionally reachable over HTTPS through the Caddy `ctrl.<base>` and
`sandbox.<base>` hosts. Owns agent sessions, prompts, workspaces, and
delegation.

**Widget sandbox** — The OpenClaw dedicated sandbox listener at
`127.0.0.1:18790` (Gateway port + 1). It serves dashboard widget iframe HTML
and public renderer assets only, never Control UI routes or user data. Browsers
load pinned dashboard widgets from `mcp.apps.sandboxOrigin`, configured by
`ATLAS_SANDBOX_ORIGIN` (loopback default `http://127.0.0.1:18790`; a public
deployment derives `https://sandbox.<base>.duckdns.org` from
`ATLAS_DUCKDNS_BASE`). The Caddy sandbox host deliberately omits frame-blocking
headers so the distinct origin can be embedded by the Control UI.
`mcp.apps.enabled` stays off; this is not the MCP Apps bridge or custom plugin
UI.

**Chat-first UI tools** — The OpenClaw built-ins enabled for ATLAS only:
`ask_user` (structured questions and chat approvals), `show_widget` (inline and
pinned mastery widgets), and `progress_card` (quiz-in-progress status, never
academic mastery). Every tutor keeps `group:ui`, `ask_user`, and `progress_card`
denied. ATLAS denies the other UI surfaces, including the real canvas tool
through `canvas*`; the bare `canvas` alias expands to `show_widget` and must
not be denied. The policy lives in `docker/openclaw.json`, which is mounted
read-only into the gateway: edit the file, run the OpenClaw config tests, then
recreate the gateway.

**Router** — The 9Router container, bound to `127.0.0.1:20128` on the host and
reachable on the Compose `edge` network at `router:20128`. Its dashboard and
management API are optionally public through the exact `https://9router.<base>`
Caddy host, while its OpenAI-compatible model API stays container-internal and
loopback-only and every model API path is blocked with 404 at the public edge.
The loopback SSH tunnel remains an optional local fallback for administration.

**Worker** — The Python process that consumes the PostgreSQL job table using
`FOR UPDATE SKIP LOCKED`, with bounded retries, exponential backoff, and a
dead-letter status. Publishes a heartbeat for health checks.

**Job** — A durable unit of background work (`kind`, `payload`, `status`,
`attempts`, `error`, `progress`, stage code, timestamps). Ingestion and
re-embedding run as jobs. The stage code is translated by the UI; error text
remains raw technical detail.

**Runtime setting** — A non-secret, allowlisted ingestion option stored in
`system_config` under `settings.ingestion.*`. Resolution is database override >
environment value > code default. Edited on `/settings` with explicit Save and
Reset, and applied to the next ingestion job. Running and retried jobs keep their
captured snapshot.

**Environment-only configuration** — Credentials, keys, database passwords,
provider URLs, ports, and image digests supplied through the environment or
Docker secrets. Never stored in `system_config` or exposed by the settings API.

**Health snapshot** — The authenticated `/api/system/health` response: status
for API, database (including migration revision), worker, gateway, and router,
plus `checked_at`, an overall status, and coded details with an English fallback.
The frontend translates the codes.

**Local-first** — All domain state, secrets, and sources stay on the host.
Cloud models receive `course` content only through 9Router; personal and
restricted content never leaves the machine.

**Compose stack** — The single-host Docker Compose project in `compose.yaml`:
`db`, `migrate`, `study`, `worker`, `sandbox`, `gateway`, `router`, and the
opt-in `caddy` edge. Application services publish only loopback ports; Caddy is
the only service allowed to publish public TCP 80/443; `db` and `worker` stay
on the internal `data` network, and the sandbox runner stays on the internal
`sandbox` network with no internet access.
