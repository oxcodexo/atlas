# ATLAS — local-first study system

ATLAS is a single-host, local-first study stack for six CIID courses. The
OpenClaw Control UI is the learning home: ATLAS chat holds quizzes, progress,
and approvals in one stable "Study" session, with the six course tutors behind
it as subagents. The React study app is the library and operations surface:
**Sources** (including batch import), **Wiki** (including merged search), a
merged **System** page with **Approvals**, and **Settings**. It keeps its own
local login and a prominent "Open ATLAS" link to the Control UI.

The stack includes PostgreSQL with pgvector, the FastAPI study service, a
durable worker, OpenClaw Gateway, 9Router, a React study app behind a local
login, health and the model doctor on System, and Docling-backed ingestion and
source viewing.

**Rollout status:** The chat-first study loop and the library management
redesign described here are implemented. The ATLAS-only UI tool policy is live,
and the study app now runs on the Tailwind CSS v4 + Radix design system with a
sidebar shell, light/dark/system themes, tutor-organized Sources, the unified
Add sources dialog, source Trash/Restore/permanent deletion and metadata
editing, wiki page deletion and course-move redirects, and redesigned Wiki,
System, Approvals, and Settings pages. The accepted target state is tracked in
[`.scratch/chat-first-study-loop/`](.scratch/chat-first-study-loop/spec.md) and
[`.scratch/library-management-redesign/`](.scratch/library-management-redesign/spec.md).

The full product specification lives in
[`.scratch/atlas/spec.md`](.scratch/atlas/spec.md). Architecture decisions are
recorded in [`docs/adr/`](docs/adr/), and the shared vocabulary is in
[`GLOSSARY.md`](GLOSSARY.md).

## What runs

| Service | Host address | Purpose |
|---|---|---|
| `study` | `http://127.0.0.1:8000` | FastAPI API and the built React study app |
| `gateway` | `http://127.0.0.1:18789`, `http://127.0.0.1:18790` | OpenClaw Gateway / Control UI and isolated widget sandbox |
| `router` | `http://127.0.0.1:20128` | 9Router dashboard and OpenAI-compatible API; dashboard optionally public at `https://9router.<base>` (model API paths blocked at the edge) |
| `caddy` | public TCP `80`, `443` (opt-in) | Caddy TLS edge for exact DuckDNS hostnames |
| `db` | internal `data` network only | PostgreSQL 17 + pgvector |
| `worker` | internal networks only | Postgres-backed job consumer and Docling ingestion |
| `sandbox` | internal `sandbox` network only | Isolated runner for registered pytest code exercises |

Application services publish only loopback ports; `db`, `worker`, and `sandbox`
have no host ports. The worker joins the `edge` network without a published
port so Docling can download its OCR models and LlamaParse can be reached when a
key is configured. The `sandbox` runner has no internet access and is the only
service with the Docker socket; it starts code-exercise containers with no
network, a read-only root, tmpfs workspaces, and a non-root user.

The optional Caddy edge publishes TCP 80/443 for a VPS deployment with a
DuckDNS base name. It serves only `https://study.<base>.duckdns.org` (Study app
and API plus public `/connect`), `https://mcp.<base>.duckdns.org/mcp`,
`https://auth.<base>.duckdns.org`, `https://ctrl.<base>.duckdns.org`,
`https://sandbox.<base>.duckdns.org`, and `https://9router.<base>.duckdns.org`
for the 9Router dashboard and management UI; every other host returns 404 at
the edge. The 9Router edge host blocks all model and compatibility API paths
(`/v1*`, `/api/v1*`, `/v1beta*`, `/api/v1beta*`, `/responses`, `/codex*`, and
`/systemone`) with 404, so model inference stays on the Compose-only URL
`http://router:20128/v1` and the loopback port `127.0.0.1:20128`.
`/mcp/{scope}` owner endpoints and Study API docs stay private inside the
Docker network. See
[Public deployment with DuckDNS and Caddy](#public-deployment-with-duckdns-and-caddy).

## Requirements

- Docker Engine with Compose v2
- `uv` (Python 3.13 is selected by `.python-version`)
- Node.js 22+ and npm for the React app and Playwright smoke test
- `openssl` for the local secret generator

## First start

```bash
./scripts/init-secrets.sh
docker compose up --build -d
docker compose ps
```

`init-secrets.sh` creates `.env` from `.env.example` if it does not exist,
appends variables added to `.env.example` since an existing `.env` was created
without overwriting current values, and generates the local Docker secrets. It
prints where the initial password is stored:

```bash
cat secrets/admin_password.txt
```

Open <http://127.0.0.1:8000>, log in as `student` with that password, and land
on **Wiki**. Use the **Open ATLAS** link to open the Control UI learning home
(`http://127.0.0.1:18789/chat/atlas`); paste `OPENCLAW_GATEWAY_TOKEN` from
`.env` when the Control UI asks for it. The Control UI is where quizzes,
progress, and approvals happen. ATLAS reads a pending approval with
`review_status`, summarizes the proposal, current and proposed content, diff,
evidence, and audit trail, asks **Approve**, **Reject**, or **Request changes**
through the structured question tool, and records the decision with
`review_decide`; the **Approvals** page remains the full-diff fallback. In the study app, open **System** to see
database, API, worker, gateway, and router health, run the model doctor, and
reach **Approvals**; **Sources** and **Wiki** manage the library. The interface
defaults to English; choose French under **Settings → Language**. The preference
is stored with the account, applies without a reload, and never translates
source text, citations, or document titles. The study app uses a left sidebar
for the four destinations—a mobile drawer on narrow screens—with a compact top
bar for page context, **Open ATLAS**, the theme menu, and the account menu. The
theme follows the operating system by default; the **Light / Dark / System**
choice is stored per browser and applied before first paint.

The first start builds the React bundle and runs `alembic upgrade head` in the
one-shot `migrate` service before `study` and `worker` start. Re-running
`docker compose up` is safe; migrations are versioned and idempotent.

To change the local password:

```bash
docker compose run --rm study atlas user-set-password
```

### Public deployment with DuckDNS and Caddy

The default stack is loopback-only. To serve it from a VPS with a free DuckDNS
base name, point the DuckDNS A record at the VPS, allow TCP 80/443 in the VPS
firewall, set `ATLAS_DUCKDNS_BASE=atlas-demo.duckdns.org` in `.env`, and start
the full stack first (`make up` or `docker compose up --build -d`). Then build
and start only the Caddy edge:

```bash
docker compose build caddy
docker compose up -d --no-build caddy
```

Caddy has no Compose `depends_on` so its build and start never rebuild or
recreate `study`, `worker`, `migrate`, or `sandbox`; it returns 502 until its
upstreams are running. The Caddy image downloads the official prebuilt Caddy
2.11.9 custom binary with the pinned `caddy-ratelimit@v0.1.0` plugin from the
`caddyserver.com` download API and verifies its SHA-256, version, and
`http.handlers.rate_limit` module during the build, so it does not compile Caddy
or keep a Go build cache on the VPS; a clean build is one ~51 MB download.
Caddyfile-only changes to `docker/caddy/Caddyfile` or `docker/caddy/sites.caddy`
just recreate the container with `docker compose up -d --no-build caddy`. Avoid
`docker compose up -d --build caddy` as a shortcut on a disk-constrained VPS,
and see the
[operations guide](docs/operations.md#building-images-on-a-disk-constrained-vps)
for sequential builds, checksum/pinning guidance, disk checks, safe build-cache
pruning, and recovery from `No space left on device (os error 28)`.

If another stack on the VPS already runs a central Caddy on ports 80/443, do
not stop it and do not start Atlas's `caddy` service. Build `atlas-caddy:0.1.0`
with `docker compose build caddy`, run the existing central Caddy container
with that same image (stock `caddy:2.8-alpine` lacks the rate-limit module),
attach it to the external `atlas_edge` network, set `ATLAS_DUCKDNS_BASE` on it,
bind-mount `docker/caddy/sites.caddy`, and add `import /etc/caddy/sites.caddy`
to the central Caddyfile. Do not copy Atlas's `http://` or `https://` catch-all
404 blocks into a shared Caddyfile because they would intercept other domains;
the central edge keeps its own global options, existing certificates, and
other sites. See
[Co-hosting Atlas through an existing Caddy edge](docs/operations.md#co-hosting-atlas-through-an-existing-caddy-edge).

Caddy obtains automatic Let's Encrypt HTTP-01 certificates for `study`, `mcp`,
`auth`, `ctrl`, `sandbox`, and `9router` under that base and proxies only the
exact paths listed in the
[operations guide](docs/operations.md#public-deployment-with-duckdns-and-caddy).
`https://9router.<base>.duckdns.org` serves the 9Router dashboard, login,
assets, and authenticated management APIs (providers, models, combos, keys);
all public model inference paths return 404 at Caddy, and Study/worker/OpenClaw
keep using `http://router:20128/v1` internally. Blank public-origin settings
derive all five Study-related HTTPS origins from the base:
`ATLAS_PUBLIC_BASE_URL` (study), `ATLAS_MCP_ORIGIN` (mcp), `ATLAS_AUTH_ORIGIN`
(auth), `ATLAS_CONTROL_UI_ORIGIN` (ctrl), and `ATLAS_SANDBOX_ORIGIN`
(sandbox) become `https://<name>.<base>.duckdns.org` unless explicitly
overridden; see the
[operations guide](docs/operations.md#configure-public-origins) for exact
values and validation rules. HTTPS
sessions get Secure cookies (including 9Router's dashboard cookie, which reads
Caddy's `X-Forwarded-Proto: https`), citation links use the public Study origin,
and the gateway allowlist includes the public Control UI origin. The Caddy edge
adds HSTS and security headers, rate-limits public login, 9Router login/admin
traffic, and Control UI traffic, blocks `/mcp/*` and API docs on the Study host,
blocks model API paths on the 9Router host, and leaves the widget sandbox
embeddable on its distinct origin. Loopback UIs remain available through an SSH
tunnel if needed (for example
`ssh -L 8000:127.0.0.1:8000 -L 18789:127.0.0.1:18789 -L 18790:127.0.0.1:18790 -L 20128:127.0.0.1:20128 <user>@<vps>`).
Public Caddy deployments must also set `OPENCLAW_TRUSTED_PROXIES` in `.env` to
the Caddy container's `atlas_edge` IP or narrow `atlas_edge` subnet CIDR and
recreate `gateway`; the default `127.0.0.1` trusts only direct localhost use, and
a missing or stale value makes the gateway reject proxied requests with HTTP 403
`proxy_attribution_required`. Never use a broad private range or `0.0.0.0/0`;
see
[OpenClaw Gateway trusted proxies](docs/operations.md#openclaw-gateway-trusted-proxies)
for the inspect commands and troubleshooting.
Changing hostnames later means updating `ATLAS_DUCKDNS_BASE`, recreating the
services, and letting Caddy issue new certificates. The full setup, firewall,
verification, and hostname-rotation checklist is in the
[operations guide](docs/operations.md#public-deployment-with-duckdns-and-caddy).

### MCP surface

Streamable HTTP MCP is available at `http://127.0.0.1:8000/mcp/{scope}` for the
seven scopes: `atlas`, `ada`, `euler`, `turing`, `codd`, `shannon`, and
`berners`. One owner/internal bearer token covers every scope; only its SHA-256
hash is stored in PostgreSQL. Issue, rotate, revoke, or inspect it without
redeploying the study service:

```bash
docker compose run --rm study atlas mcp-token-rotate
docker compose run --rm study atlas mcp-token-status
docker compose run --rm study atlas mcp-token-revoke
```

The rotate command prints `ATLAS_MCP_TOKEN=<token>` once. Put it in `.env` and
recreate the gateway; the owner can also issue or rotate it from Settings in the
Study app. The gateway keeps each workspace on its own `/mcp/{scope}` URL, and
the study service uses the path scope as the effective write and assessment
scope. Legacy per-scope `ATLAS_<ID>_MCP_TOKEN` values and the explicit
`--scope <scope>` rotation option remain accepted as a fallback. A rotation
invalidates the old token on the next request. The read tools are `wiki_index`,
`wiki_search`, `wiki_get`,
`source_search`, `source_get_page`, `wiki_lint`, `user_profile`, `quiz_get`,
`quiz_attempts`, `quiz_progress_get`, `progress_get`, and `mastery_get`.

ATLAS reads any course's quiz through a **student-safe quiz view** that
withholds every item's `answer_key` and `rationale` while keeping public
`starter_code`; a tutor reads full detail only for its own course, and
cross-course tutor reads return `mcp.forbidden_scope`. For an unapproved or
`pending_review` quiz, `quiz_get` returns status metadata without items so
ATLAS cannot ask gated questions. `quiz_attempts` reads graded attempt history or one
attempt detail (submitted versus correct answer, rationale, citations, and
mastery delta): ATLAS sees across courses and each tutor sees only its own
course. Attempts store quiz snapshot fields, so old attempts stay readable even
after the quiz is removed. `quiz_progress_get` reads durable in-progress state
for one quiz or lists in-progress quizzes with their safe views.

The write tools are scoped to the token, never to arguments supplied by the
model. `wiki_apply` creates or updates a draft and commits it to Git with the
actor, page, and status; a tutor token can write only its own course, and the
ATLAS token can write only synthesis pages. `wiki_propose` creates a diff and a
pending review item without changing the approved page; approved and deprecated
pages cannot be overwritten through either tool. `review_submit` files a normal
or exam-critical review item, and `review_status` reads one item or lists
items. Tutors see only their own course in `review_status`; ATLAS sees every
course. `review_decide` is the ATLAS-only approval write: it approves, rejects,
or requests changes on a pending item, requires a reason for Reject and Request
changes, applies the same evidence gate as the Approvals page, and audits the
decision, actor, timestamp, and reason. A tutor token cannot decide a review
item, even when it calls the ATLAS prefix, and the scope guard blocks the call
at the gateway. `quiz_generate` and `quiz_grade` are tutor-only and use the
token's course; `quiz_progress_get` reads durable progress for ATLAS across
courses and for a tutor's own course only, while `quiz_progress_save` is
ATLAS-only. Saving progress validates the current item, merges submitted
answers, and never grades, creates an attempt, or touches mastery.
Exam-critical and other unapproved or unready quizzes remain blocked for
progress and grading until a human approves every item; `quiz_get` still shows
the status metadata (without items) so ATLAS can point the student to
Approvals. Quiz-item review proposals redact `answer_key` and `rationale` from
`proposal`, `proposed`, and `diff` for ATLAS; the Approvals page keeps the full
view.
`sandbox_run` is tutor-only and runs one registered exercise from the token's
course as a practice dry run: it never creates an attempt or changes mastery.
It returns only sanitized status, feedback, test counts, and duration, never
raw pytest output or hidden tests. `progress_get` and `mastery_get` read
mastery for a tutor's own course and for every course when called with the
ATLAS token. At the gateway, assessment reads (`quiz_get`, `quiz_attempts`,
`quiz_progress_get`, `progress_get`, `mastery_get`, and `review_status`) are
bound to the caller's own prefix, `review_decide` and `quiz_progress_save` are
bound to the ATLAS agent and its own prefix, and wiki and source reads stay
cross-course. `quiz_generate` and `quiz_grade` remain tutor-only. Every write
is audited, and `wiki_apply` also updates the wiki indexes and write log in its
Git commit.

`personal` and `restricted` source material is excluded from every MCP result;
an explicit read attempt returns the structured `mcp.sensitivity_blocked` error
and writes a `sensitivity.blocked` audit row.

### Quizzes in chat

ATLAS infers the quiz setup (course, concepts, count, difficulty, and mode)
from the request, context, and mastery, asks a clarifying question only when
course, concepts, or mode are genuinely ambiguous, and confirms the setup in
one line before generating. All four modes share the loop: `multiple_choice`,
`numeric`, `short_answer`, and `code`. The course tutor generates, validates,
and persists the complete quiz before the first question; ATLAS reads the
student-safe view and asks one question at a time through `ask_user` with a
`timeoutSeconds` wait longer than the 900-second default (for example 1800,
clamped 30–3600). Multiple-choice questions show their choices; numeric and
short-answer questions are asked in prose; code questions include the public
`starter_code` and ask the student to paste a fenced code block, from which
ATLAS strips the fence and language tag before saving raw code.

Progress is persisted after each submitted answer through `quiz_progress_save`,
which merges answers into the persisted list, so a timeout, cancelled turn,
reload, or new session resumes the same quiz through `quiz_progress_get`
without regrading. The tutor grades once at the end through `quiz_grade`:
numeric answers use the stored tolerance, short-answer answers go through the
rubric and judge path, and code answers run the registered exercise in the
study sandbox with hidden tests. A low-confidence short-answer grade stays
provisional: it enters Approvals as a `short_answer_grade` item, mastery stays
unchanged until approval, and ATLAS explains that state in chat. The final
chat result shows score, correct/total, duration, submitted versus correct
answer, rationale, citations, and mastery delta per item; code items include
only sanitized sandbox feedback, never raw test output or hidden tests, and
`quiz_attempts` keeps the history. Exam-critical quizzes stay `pending_review`
until every item is approved; ATLAS does not ask their questions before
approval and points the student to Approvals. The course tutor persists the
quiz; ATLAS owns `quiz_progress_save` and can read progress with
`quiz_progress_get`. The tutor's `sandbox_run` tool remains a practice dry run
that creates no attempt and never changes mastery; the OpenClaw agent sandbox
is never used for grading, and the study sandbox is the only code-exercise
runner.

### 9Router and OpenClaw

- 9Router dashboard: `https://9router.<ATLAS_DUCKDNS_BASE>` on a public
  deployment (for example
  <https://9router.atlas-demo.duckdns.org>) or the loopback fallback
  <http://127.0.0.1:20128>. The initial dashboard password is
  `ROUTER_INITIAL_PASSWORD` in `.env`. Configure providers, models, and combos
  and create a 9Router API key in the dashboard, then set
  `ATLAS_ROUTER_API_KEY` in `.env` and recreate `study`, `worker`, and
  `gateway`:

  ```bash
  docker compose up -d --force-recreate study worker gateway
  ```

  The public `9router.<base>` host blocks all model API paths with 404. Study,
  worker, and OpenClaw use the Compose-only URL `http://router:20128/v1`; never
  configure the public dashboard host as `ATLAS_ROUTER_URL`.
- OpenClaw Control UI: <http://127.0.0.1:18789> locally or `https://ctrl.<base>`
  on a public deployment. The gateway token is `OPENCLAW_GATEWAY_TOKEN` in
  `.env`. If the first connection reports an unapproved device, run
  `docker compose exec gateway openclaw devices list` and
  `docker compose exec gateway openclaw devices approve <id>`, then retry. For a
  public Caddy deployment, set `OPENCLAW_TRUSTED_PROXIES` to the Caddy
  container's `atlas_edge` IP or narrow `atlas_edge` subnet CIDR and recreate
  `gateway` (see
  [OpenClaw Gateway trusted proxies](docs/operations.md#openclaw-gateway-trusted-proxies)).
- The health page only proves that both services are reachable. The model doctor
  proves chat, tool calling, JSON, and embeddings once providers are configured.
- Never commit `.env`; keep it mode `600`. The init script generates
  `ROUTER_INITIAL_PASSWORD` and `ROUTER_JWT_SECRET`. Use a strong unique
  dashboard password, rotate `ROUTER_JWT_SECRET` and recreate `router` if it
  leaks, and keep the public 9Router hostname unshared if remote dashboard
  access is not needed.

### ATLAS coordinator and course tutors

`docker/openclaw.json` defines ATLAS and the six confirmed course tutors as
separate OpenClaw agents on the `ninerouter` provider
(`http://router:20128/v1`, OpenAI-compatible API). Each agent has its own
workspace under `docker/openclaw/workspace-<id>`, session store, model
assignment, and the internal study MCP token. ATLAS resolves the course and delegates
through `sessions_spawn`; it never answers a course question from its own
knowledge. The course map is recorded in
[ADR-0009](docs/adr/0009-confirmed-course-tutor-mapping.md).

Agents may read every course, but they write only their own scope: ATLAS writes
synthesis pages (never tutor pages), and each tutor writes its course. The study
service enforces each request's path scope, and the `atlas-scope-guard` gateway
plugin blocks a call that borrows another agent's write or assessment prefix.

The chat-first UI tools are enabled only for ATLAS: `ask_user` for
structured questions, `show_widget` for inline and pinned widgets, and
`progress_card` for quiz-in-progress status. Tutors keep `group:ui`, `ask_user`,
and `progress_card` denied. ATLAS removes the `group:ui` deny to keep
`show_widget` and explicitly denies `browser`, `screen`, `dashboard`,
`terminal`, `portal`, and `canvas*`; the bare `canvas` alias expands to
`show_widget`, so the glob denies the real canvas tool without re-denying the
widget tool. Shell, filesystem, gateway/config, web, memory, messaging,
automation, and other host tools are denied for every agent.
`docker/openclaw.json` is mounted read-only into the gateway: edit it, run the
OpenClaw config tests, then recreate the gateway.

1. Configure tool-capable models in 9Router. Each agent reads
   `OPENCLAW_<ID>_MODEL` (default `atlas-reasoning`); every selected model must
   support tool calling. Keep ATLAS on a stronger model: a lightweight model can
   skip the mandatory `sessions_spawn` and answer a course question itself. The
   versioned entries use a 200k context window and 32k output budget, matching
   the default `atlas-reasoning` route and fitting Gemini 3.5 Flash Lite's
   published 1M / 65k limits. Lower those values when selecting a smaller model,
   or raise `contextWindow` and set `contextTokens` if a larger active budget is
   justified.
2. Issue the single internal MCP token and paste the printed value into
   `ATLAS_MCP_TOKEN` in `.env` (the same value covers every agent's scoped
   endpoint; legacy `ATLAS_<ID>_MCP_TOKEN` values still work as a fallback):

   ```bash
   docker compose run --rm study atlas mcp-token-rotate
   ```

3. Recreate the gateway. The entrypoint copies the versioned prompts into the
   state volume and regenerates each scoped MCP bundle:

   ```bash
   docker compose up -d --force-recreate gateway
   docker compose exec -T gateway node dist/index.js agents list
   ```

The Control UI is the manual path. `make smoke-atlas` runs one question per
course through ATLAS, checks the delegation envelope, reply language, and cited
answer, then verifies the gateway delegation audit and the per-scope study audit.
`make smoke-ada` remains the deeper single-tutor API and browser suite. See the
[operations guide](docs/operations.md#atlas-delegation-smoke-tests-and-audits)
for audit commands and failure troubleshooting.

For answer quality, `make golden-set-check` validates the twenty ADA reference
questions and citations against the live sources without calling a model.
`make golden-set` sends every question through the tutor and saves an accuracy,
citation, tool-use, and latency report under `evals/<course>/runs/`. Pass
`COURSE=euler` (or another course code) to run that course's set. This is a
manual, on-demand evaluation, not a pass/fail CI test; see the
[operations guide](docs/operations.md#golden-set-evaluation) and the
[replication checklist](docs/replication.md).

### Model doctor

Run the doctor after configuring a provider and `ATLAS_ROUTER_API_KEY` in
9Router, **before the first ingestion**, and again whenever you change
`ATLAS_CHAT_MODEL` or `ATLAS_EMBEDDING_MODEL`. The model IDs must match the IDs
configured in 9Router.

From the CLI:

```bash
docker compose run --rm study atlas doctor
docker compose run --rm study atlas doctor --json   # machine-readable
```

From the study app: **System → Run doctor**.

ATLAS sends an explicit `"stream": false` on non-streaming 9Router
chat-completion calls (doctor, drafting, and quizzes) so 9Router 0.5.112 combo
routing does not misclassify them. `ATLAS_CHAT_MODEL` may be a combo ID such as
`atlas-reasoning` or a direct model ID.

### Sources and ingestion

Open **Sources** to see active documents grouped into the six tutor sections in
fixed order (ADA, EULER, TURING, CODD, SHANNON, BERNERS), each with a count and
remembered collapse state; empty tutors stay hidden unless selected. The toolbar
filters by title/filename metadata search plus tutor, document type, format,
status, and sensitivity, and stores the view in the URL. **Add sources** opens
one dialog for one or many PDF, DOCX, PPTX, Markdown, or image files with
drag-and-drop, a pre-upload table with auto-detected titles/kinds and
course/document-type/sensitivity defaults plus per-file overrides, independent
per-file progress and retries, and per-file duplicate **Skip** or **Add as new
version** choices. There is no separate single-file upload form; the backend
single-file endpoint remains compatible. The **document type** is the
pedagogical kind: `slides`, `td` (tutorial/exercises), `exam`, `external`, or
`notes`. It is separate from the **format** (`pdf`, `docx`, `pptx`, `md`,
`image`, or `other`), which is derived from the recorded media type for display
and filtering. Format is never an upload field and is not stored in the
database; the page shows both as separate badges and filters by either. The
**Active** and **Trash** tabs separate active material from trashed documents;
Trash lists one entry per document with its metadata, version information,
**Restore**, and **Delete permanently**.

The file is hashed with SHA-256 and stored immutably in the shared `sources`
volume. Single-file uploads reject the same bytes as a duplicate; batch imports
detect content-hash duplicates per file and let the student choose **Skip** or
**Add as new version** of the existing document.

A durable `source.ingest` job converts the file with Docling into page-level
Markdown, text, tables, formulas, page numbers, and normalized bounding boxes.
The job card shows progress, the current stage, attempts, and the error message;
**Reingest** retries from the stored file without a new upload. Replacing a
source with different bytes creates the next version and keeps the previous
version readable for old citations. **Move to Trash** acts on the whole document
and all versions, cancels queued or running ingestion, hides it from active
Sources, search, Wiki, embeddings, and MCP, and withdraws its generated wiki
source page while preserving the Markdown and Git history. Existing citation
links still open a read-only **In Trash** viewer with **Restore**; restoring
returns each version to its prior lifecycle state, requeues incomplete
ingestion, republishes the wiki page with the same identity, and restores active
visibility and indexes. Trash and Restore are audited and visible through
System.

Active source cards and the source viewer offer **Edit metadata** for the title,
course, document type, and sensitivity. Edits apply to every version of the
document and never change the stored bytes, SHA-256 hash, media format, or
version number. Title and document type changes refresh the generated wiki
source page, its evidence, and its badges in place without changing page
identity. Changing the course moves the source to the new tutor's section and
moves its generated wiki source page into the new tutor namespace while keeping
its identity semantics; prior page ids and paths are stored as frontmatter
aliases so old wiki links, lookups, and `/wiki/:pageId` URLs redirect to the
moved page across rebuilds, restarts, and repeated moves. Every successful edit
is audited with the actor and before/after values. Changing sensitivity requires
a confirmation explaining the local-only boundary and an explicit acknowledgement
in the request: tightening to `personal` or `restricted` immediately withdraws
the generated wiki page, removes chunk and page embeddings, and excludes the
source from MCP and cloud surfaces while keeping owner-local full-text search;
loosening back to `course` republishes the page and queues embedding indexing.
Trashed sources stay read-only and reject metadata edits.

**Delete permanently** is offered per trashed document (there is no Empty Trash).
A consequences dialog names the source, versions, stored file, extracted pages,
embeddings, and generated wiki page before confirming. The purge removes every
version, extracted page, chunk, embedding, nullable batch reference, and the
generated wiki page's Markdown, index rows, and Git deletion commit, while
cancelling outstanding jobs. Content-addressed stored blobs are deleted only
when no remaining source version or pending batch item references the same
content. If any other wiki page cites a version of the document as evidence,
purge is refused with `source.purge_blocked` and a structured list of citing
page titles and identifiers; the document's own generated page is excluded, and
retrying succeeds after those citations are removed. Historical quiz attempts
and review citations stay stored and render unavailable citations without
errors. Permanent deletion is audited and visible in System.

The **Wiki** home leads with one prominent search box whose query and filters
live in the URL, with results grouped into **Wiki pages** and **Source
passages**; browse results filter by tutor, page type, and status, and lint is
summarized in an expandable panel. **New note** and **Draft concept** open
dialogs instead of occupying permanent index space. Wiki pages of type **note**,
**concept**, **synthesis**, and **report** can be deleted from the page view.
Before deletion, a confirmation dialog lists incoming links and pending review
items; confirming removes the Markdown file
and its index rows (links, evidence, embeddings, and concepts), withdraws
pending review items, and commits the deletion to Git with actor metadata. Other
pages keep their links, but incoming links to the deleted page render as
“Page deleted”; deletion is recorded as a `wiki.page.delete` audit row visible
through System. Generated source pages expose no delete action and follow their
source. Git history is the only recovery path; there is no Wiki Trash or undo UI.

Open **Settings → Ingestion** to change formula enrichment, the LlamaParse
fallback flag, and the quality threshold without editing `.env` or restarting
the stack. Each setting shows its effective value, code default, reset value,
and source (`Database override`, `Environment`, or `Code default`). **Save**
writes all three values atomically; **Reset** deletes the database overrides and
restores the environment value, or the code default when no environment value
is set. A saved change applies to the next ingestion job, while a running or
retried job keeps the snapshot captured when it started. Secrets, credentials,
provider URLs, ports, API keys, image digests, and model assignments are never
shown or edited here.

The three environment defaults are forwarded to both `study` and `worker`:

```text
ATLAS_DOCLING_FORMULA_ENRICHMENT=true
ATLAS_INGESTION_QUALITY_THRESHOLD=0.5
ATLAS_LLAMAPARSE_FALLBACK_ENABLED=true
```

Each page passes a local quality gate using text length, language detection,
and Docling's page confidence. The threshold comes from the job snapshot. When a
page fails and `LLAMA_CLOUD_API_KEY` is set and the fallback flag is enabled,
**course** pages are retried through LlamaParse and the engine is stored per
page. `personal` and `restricted` pages always stay local. The viewer highlights
a citation box; links such as
`/sources/<id>?page=2&bbox=0.1,0.2,0.6,0.3` open the exact page and box, and a
`quote` parameter locates the matching block when no box is supplied.

Docling downloads OCR models on the first image ingestion and caches them in the
`docling-cache` volume. The first run can take a minute.

The doctor makes five checks against the configured 9Router endpoint only: chat,
tool calling, strict JSON output, embeddings, and embedding dimension. Every
check reports pass or fail with the model used, latency, the observed dimension
where relevant, a stable code with interpolation parameters, and an actionable
English fallback message that the interface translates into the active language.
There is no fallback endpoint.

A successful run pins the chat model, embedding model, and embedding dimension
in `system_config`; `/system` shows the last run, its timestamp, each check, and
the pinned dimension. Later runs compare the configured embedding model and the
observed dimension with the pinned values, so an unplanned model or dimension
change becomes a visible failure instead of a silent mixed index.

| Failure code | Meaning | What to do |
|---|---|---|
| `router_unreachable` | 9Router is not reachable at `ATLAS_ROUTER_URL`. | Start the `router` service and check the URL. |
| `router_timeout` | 9Router did not answer before `ATLAS_DOCTOR_TIMEOUT_SECONDS`. | Check router/provider load and raise the timeout only if justified. |
| `router_auth_failed` | 9Router rejected the API key (HTTP 401/403). | Fix `ATLAS_ROUTER_API_KEY` in `.env` and recreate `study`. |
| `chat_failed` / `chat_empty` | Chat returned an HTTP error or no text. | Check `ATLAS_CHAT_MODEL` and the provider in 9Router. |
| `tool_failed` / `tool_missing` / `tool_invalid_arguments` | The tool call failed, was not attempted, or sent invalid arguments. | Check the provider, then choose a tool-capable model in 9Router. |
| `json_failed` / `json_unsupported` / `json_invalid` | The JSON call failed, was refused, or returned the wrong JSON. | Check the provider, then choose a model that supports `response_format` `json_schema`. |
| `embedding_failed` / `embedding_invalid` | The embedding call failed or returned no numeric vector. | Check `ATLAS_EMBEDDING_MODEL` and the embedding provider. |
| `embedding_model_changed` | The configured embedding model differs from the pinned one. | Keep the pinned model, or plan a full re-embed and clear the pinned keys before switching. |
| `dimension_mismatch` | The observed dimension differs from the pinned or explicit one. | Keep the pinned model, or plan a full re-embed before changing the dimension. |
| `dimension_unverified` | The embedding check failed, so the dimension cannot be trusted. | Fix the embedding failure first. |

The optional `ATLAS_EMBEDDING_DIMENSION` setting pins an expected dimension
explicitly. Leave it empty to let the first successful doctor run pin the
observed dimension. Changing the embedding model still requires a planned
re-embed: the doctor keeps the old pin and reports `embedding_model_changed`
until the pinned `system_config` keys are cleared. The ingestion re-embed
workflow will automate that reset.

## Configuration and secret permissions

All local configuration is read from `.env` (mode `600`). Secrets that Docker
can mount as files are stored under `secrets/` (directory mode `700`, files mode
`600`) and passed to containers with `*_FILE` variables:

| Secret file | Used by |
|---|---|
| `secrets/db_password.txt` | `db` (`POSTGRES_PASSWORD_FILE`) and `study`/`worker`/`migrate` |
| `secrets/secret_key.txt` | `study`, `worker`, `migrate` — application secret reserved for signing/encryption as features land |
| `secrets/admin_password.txt` | first-run local account bootstrap |
| `secrets/restic_password.txt` | `study` and `worker` — restic repository encryption |

The gateway token and 9Router credentials stay in `.env` because those images
read them from environment variables. `.env`, `secrets/`, and generated
frontend/test artifacts are git-ignored. Never commit them.

```bash
chmod 700 secrets
chmod 600 secrets/* .env
```

Configuration is validated at boot. The stack refuses to start if the database
password or a 32+ character `ATLAS_SECRET_KEY`/`ATLAS_SECRET_KEY_FILE` is
missing.

## Backups and restore

The worker creates a daily backup when `ATLAS_BACKUP_ENABLED` is set and a
restic password is configured. Each run stages a PostgreSQL custom-format dump,
a Git bundle of the wiki, a tarball of the sources, and a tarball of the
configuration listed in `ATLAS_BACKUP_CONFIG_PATHS` and
`ATLAS_BACKUP_CONFIG_DIRS`, then stores them in the encrypted restic repository.
Retention keeps the newest snapshot in each of the last
`ATLAS_BACKUP_KEEP_DAILY` days, `ATLAS_BACKUP_KEEP_WEEKLY` weeks, and
`ATLAS_BACKUP_KEEP_MONTHLY` months.

The system page shows the latest run, its size and status, and the last
successful restore rehearsal. Rehearsals run after each scheduled backup unless
`ATLAS_BACKUP_RESTORE_TEST=false`; they restore the dump into a scratch database
and verify the wiki bundle and archives without touching live data.

To rebuild the stack from the latest backup:

```bash
scripts/restore.sh
```

The script stops `study` and `worker`, restores the database, wiki, and sources,
and writes configuration files to `restored-config/` for review before copying
them back into the repository. Set `ATLAS_RESTORE_CONFIG_TARGET` to choose a
different host directory. Manual operations are also available inside the study
container:

```bash
docker compose run --rm --no-deps study atlas backup-run --test-restore
docker compose run --rm --no-deps study atlas backup-list
```

## Development

The Compose stack is the supported full-stack development environment:

```bash
docker compose up --build -d
docker compose logs -f study worker
```

For day-to-day work, avoid rebuilding the production image. The development
overlay mounts the working tree into the existing image and reloads uvicorn:

```bash
cd frontend && npm ci   # first time only
cd ..
make dev
```

`make dev` builds the SPA, rebuilds the small `atlas-sandbox:0.1.0` runner
image, and recreates `study` and `worker` with `src/` bind-mounted at
`/app/src`. Source edits reload the API automatically; the study image is not
rebuilt. Run `make dev-migrate` after adding or changing a migration.
The overlay also mounts `frontend/dist/` read-only, so frontend changes need
only:

```bash
npm --prefix frontend run build
```

Refresh the browser afterwards. For HMR instead, run the Vite dev server:

```bash
npm --prefix frontend run dev
```

Vite proxies `/api` to `http://127.0.0.1:8000`; open
<http://127.0.0.1:5173>.

The overlay uses the already-built image, so rebuild once after changing
Python dependencies, the Dockerfile, or other image contents:

```bash
make up
```

The Dockerfile installs Python dependencies before copying `src/`, so
source-only rebuilds reuse the large dependency layer; the later project-install
step uses `uv pip install --no-deps` instead of re-syncing the dependency set.
`make up` builds the study image and sandbox sequentially and then starts with
`--no-build`. On a disk-constrained VPS, build services one at a time and see
[Building images on a disk-constrained VPS](docs/operations.md#building-images-on-a-disk-constrained-vps).

The `db` service is intentionally not published to the host, so Alembic and
uvicorn are not run directly on the host against the Compose database. Use the
one-shot `migrate` service for migrations, or point `ATLAS_DATABASE_URL` at a
separate local PostgreSQL when working outside Compose.

Backend tests run on the host and start their own disposable PostgreSQL
container:

```bash
uv sync
uv run pytest
```

### Checks

```bash
make lint          # ruff + frontend typecheck
make typecheck     # mypy + tsc
make test          # pytest against a real PostgreSQL testcontainer
make e2e           # build SPA + Playwright browser suite
```

`make test` requires a running Docker daemon because it starts
`pgvector/pgvector:pg17` through testcontainers and applies the same Alembic
migrations used in production. The Playwright browser suite starts its own
disposable PostgreSQL container and the real FastAPI app, then verifies login
and language persistence, the protected shell (sidebar navigation, mobile
drawer, theme persistence, Open ATLAS origins), `/system` health cards,
ingestion-settings save/reload/reset, Sources tutor grouping and URL-backed
filters, the unified Add sources dialog and batch flows, source citation
fidelity across a language switch, source Trash/Restore, permanent deletion
with its citation guard, source metadata editing with the sensitivity
confirmation guard and course-move wiki redirects, sensitivity badges, wiki
search-first home and create dialogs, wiki create/edit/approve/search, wiki
deletion with impact and deleted-link state, review approve and
request-changes flows, saved quiz/attempt history and starter-code feedback,
hybrid search filters and citation deep links, friend key management and
Settings OAuth connection revocation, the public `/connect` page and copyable
prompt, public Study/Control UI origin links, and logout.

## API and security

- `GET /health` — unauthenticated liveness probe.
- `GET /api/auth/csrf` — issues the CSRF cookie/token used by the login form.
- `POST /api/auth/login` — Argon2id login; HttpOnly, SameSite=Lax session cookie.
- `GET /api/auth/session` — current user, CSRF token, expiry.
- `POST /api/auth/logout` — revokes the server-side session.
- `GET /api/system/health` — authenticated health snapshot with timestamp.
- `GET /api/system/doctor` — last model doctor run and pinned configuration.
- `POST /api/system/doctor` — run the model doctor (CSRF required).
- `GET /api/system/jobs` — recent jobs with progress, stage, attempts, and errors.
- `GET /api/system/backups` — backup runs, retention policy, and restore-test history.
- `GET /api/system/audit` — recent audited authentication, agent-write, review, and grading events.
- `GET /api/system/usage` — token, latency, and estimated-cost totals by day and task.
- `GET /api/settings` — allowlisted ingestion settings with effective, code default, reset value, source, and constraints.
- `PUT /api/settings/ingestion` — save all three ingestion values atomically (CSRF required).
- `DELETE /api/settings/ingestion` — remove the database overrides and restore environment or code values (CSRF required).
- `GET /api/sources` — latest source version per document, including the derived `format`; `view=trash` lists trashed documents instead of active ones.
- `POST /api/sources` — multipart upload with `file`, `title`, `course`, `kind`, and `sensitivity`.
- `GET /api/sources/{id}` — source metadata, job state, and pages.
- `PATCH /api/sources/{id}` — update active source `title`, `course`, `kind`, and `sensitivity` across all versions without changing stored bytes, hash, format, or version; title/kind refresh the generated wiki source page in place, while course changes move the source to the new tutor grouping and move its generated wiki source page into the new course namespace with prior ids and paths preserved as frontmatter `aliases`. Sensitivity changes require `sensitivity_acknowledged: true`, tighten to withdraw the page and remove embeddings, or loosen to republish and queue embedding indexing; every successful change writes a `source.metadata_update` audit row with before/after values. Wiki sync failures return `503 source.metadata_sync_failed` and roll back the edit; embedding refresh failures are logged and queued (CSRF required).
- `GET /api/sources/{id}/pages` and `GET /api/sources/{id}/pages/{n}` — page text, Markdown, blocks, and bounding boxes.
- `POST /api/sources/{id}/versions` — upload a replacement file as a new version.
- `POST /api/sources/{id}/reingest` — queue a fresh ingestion job from the stored file.
- `POST /api/sources/{id}/trash` — move the document and all versions to Trash, cancelling queued or running ingestion and withdrawing its generated wiki source page (CSRF required).
- `POST /api/sources/{id}/restore` — restore the document, return versions to their prior states, requeue incomplete ingestion, and republish the wiki source page (CSRF required).
- `POST /api/sources/{id}/purge` — permanently delete a trashed document and all versions, pages, chunks, embeddings, batch links, and its generated wiki source page, deleting shared content-addressed blobs only when unreferenced. Returns `409 source.not_trashed` if not in Trash, `409 source.purge_blocked` with `citing_pages` when other wiki pages cite the document, or `500 source.purge_failed` if wiki deletion fails; writes a `source.purge` audit row (CSRF required).
- `GET /api/sources/batches` and `GET /api/sources/batches/{id}` — recent durable batch imports and per-file states, progress, errors, and duplicate metadata.
- `POST /api/sources/batches` — multipart batch upload with files, defaults, and per-file `items` metadata.
- `POST /api/sources/batches/{id}/items/{item_id}/retry` — retry a failed batch file from its stored upload.
- `POST /api/sources/batches/{id}/items/{item_id}/duplicate` — resolve one content-hash duplicate as `skip` or `add_version`.
- `GET /api/search` — hybrid source-and-wiki search with reciprocal rank fusion, trust/recency boosts, `degraded` fallback metadata, evidence, and citation links. The authenticated owner's search also includes `personal` and `restricted` sources through full-text matching; they are never embedded or exposed through MCP.
- `GET /api/search/sources` — source-only French/English full-text chunks with source, page, bounding box, snippet, and citation link; filter with `course`, `kind`, and `format`.
- `GET /api/wiki/pages` — browse and rank wiki pages with `q`, `course`, `type`, and `status` filters; approved pages rank above drafts.
- `POST /api/wiki/notes` — create a student note in `ADA`-style course namespaces, commit it to Git, and regenerate the indexes (CSRF required).
- `POST /api/wiki/concepts/draft` — draft a cited AI concept page from approved source evidence, with request-language detection, an optional exam-critical tier, and a pending review item; router failures save a retryable draft (CSRF required).
- `GET /api/wiki/pages/{id}` and `GET /api/wiki/pages/{id}/history` — page content, provenance, evidence, and Git history; page lookup resolves persisted alias ids (and alias paths on the page endpoint) to the current moved page.
- `PUT /api/wiki/pages/{id}` and `POST /api/wiki/pages/{id}/revert` — edit or revert a draft note (CSRF required); approved pages return `wiki.page_locked`.
- `POST /api/wiki/pages/{id}/approve` and `/deprecate` — approve a draft through the review rules or deprecate a page, committing the result to Git (CSRF required).
- `GET /api/wiki/pages/{id}/delete-impact` — preview incoming links and pending review items before deleting a note, concept, synthesis, or report page; generated source pages return `409 wiki.source_page_not_deletable`.
- `DELETE /api/wiki/pages/{id}` — delete an eligible page's Markdown file and index rows (links, evidence, embeddings, concepts), withdraw pending review items (`withdrawn`), commit the deletion to Git with actor metadata, and write a `wiki.page.delete` audit row; source pages return `409`, and missing or withdrawn pages return `404 wiki.page_not_found` (CSRF required).
- `GET /api/wiki/lint` and `POST /api/wiki/reindex` — lint findings on demand and rebuild the database index from Markdown.
- `GET /api/review/items` — list review items with `kind`, `tier`, `status` (`pending`, `approved`, `rejected`, `changes_requested`, or `withdrawn`), and `course` filters.
- `GET /api/review/pending-count` — total pending approval items, independent of list filters and page limits.
- `GET /api/review/items/{id}` — review detail with the current/proposed diff, evidence status, and audit trail.
- `POST /api/review/items` — submit a page, quiz item, or exam simulation for review (CSRF required).
- `POST /api/review/items/{id}/decide` — approve, reject, or request changes; decisions are audited and page approvals commit to Git (CSRF required).
- `POST /api/review/seed` — create or reuse the seeded demo draft for the review queue (CSRF required).
- `POST /api/quizzes/generate` — generate an evidence-grounded practice quiz from approved wiki pages, or a code quiz from the registered exercise catalog (CSRF required).
- `GET /api/quizzes` and `GET /api/quizzes/{id}` — list generated quizzes and read items, provenance, status, resolved citations, and code starter code. Approved quiz detail hides answer keys and rationales until an attempt is graded; pending-review detail keeps them.
- `POST /api/quizzes/{id}/attempts` — grade multiple-choice, numeric, short-answer, and code attempts with per-item feedback. Code attempts run hidden pytest tests in the isolated sandbox and store only sanitized status, counts, and feedback (CSRF required). Attempts on a quiz that is not approved return `409 quiz.not_ready`.
- `GET /api/quizzes/{id}/attempts` — timestamped attempt history with answers, scores, durations, item IDs, and concept IDs.
- `GET /api/progress` — mastery heatmap, weak concepts, recent attempts, and suggested next concept, filterable by `course`.
- `GET /api/progress/concepts/{id}` — one concept's Beta estimate, confidence, band, prerequisites, dependants, and supporting attempts.
- `GET /api/progress/attempts` — attempt summaries with per-concept mastery bands, filterable by `course` and `concept_id`.
- `POST /mcp/{scope}` — Streamable HTTP MCP with the single internal bearer token; the path scope is the effective scope for read/write/assessment checks, and the endpoint rejects `personal`/`restricted` content. The public friend boundary is exact `POST /mcp` with a friend API key or OAuth token.

Every state-changing request under `/api` requires a `X-CSRF-Token` header that
matches the CSRF cookie. Login failures are rate-limited per username and IP in
PostgreSQL, so the limit survives process restarts. Sessions are server-side
rows and logout deletes the row immediately.

## Project layout

```text
src/atlas/          FastAPI app, auth, health, model doctor, ingestion, wiki, MCP, worker, CLI
migrations/         Alembic migrations (auth, model doctor, sources, pages, chunks, wiki index, MCP tokens)
frontend/           React + Vite study shell and Playwright smoke tests
docs/adr/           architecture decision records
docs/operations.md  setup, health, storage, Git history, and secret-handling notes
tests/              API/auth/worker/ingestion/wiki tests against real PostgreSQL
compose.yaml        Compose stack with loopback services and optional Caddy edge
```

## Scope boundaries

The study app keeps exactly four destinations: **Sources**, **Wiki**, **System**,
and **Settings**. Dashboard, Quizzes, Progress, and Search pages are removed;
legacy URLs show a moved-to-ATLAS-chat notice or redirect to the surviving
destination, while quiz and progress API endpoints stay available to ATLAS chat.
The schema and service boundaries remain deliberately small so later work can
land without reshaping auth, the worker, the source pipeline, the wiki write
path, or the MCP read surface. Public VPS exposure is opt-in through the Caddy
edge and exact DuckDNS hostnames; the default Compose stack keeps every
application port loopback-only. Public exposure includes only the 9Router
dashboard and management UI on `https://9router.<base>`; the 9Router model API
remains internal (`http://router:20128/v1` and loopback `127.0.0.1:20128`).
