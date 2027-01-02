# Course replication checklist

ATLAS ships a fixed v1 topology of six course codes: `ada`, `euler`, `turing`,
`codd`, `shannon`, and `berners`. ADA is the reference implementation. EULER,
TURING, CODD, SHANNON, and BERNERS each prove that a course can be configured,
taught, quizzed, evaluated, and isolated without a schema change. Use this
checklist when replicating the same treatment to another course in the fixed
topology.

The stable key is the course code. Display titles, tutor personas, and model
choices are presentation and configuration; they never rename stored data. See
[ADR-0009](adr/0009-confirmed-course-tutor-mapping.md) and
[ADR-0010](adr/0010-language-policy.md).

## EULER replication record

| Setting | EULER value | Where |
|---|---|---|
| Course code | `euler` | `src/atlas/scopes.py`, `frontend/src/api.ts` |
| French title | `Mathématiques Appliquées à l'IA` | `frontend/src/locales/fr.json` (`courses.euler.title`), ADR-0009 |
| English title | `Applied Mathematics for AI` | `frontend/src/locales/en.json` (`courses.euler.title`), ADR-0009 |
| Tutor | `EULER`, emoji 📐 | `docker/openclaw.json` `agents.entries.euler`, `workspace-euler/IDENTITY.md` |
| Model env | `OPENCLAW_EULER_MODEL` (default `atlas-reasoning`) | `.env.example`, `compose.yaml` gateway env, `docker/openclaw.json` provider model entry |
| MCP token env | `ATLAS_MCP_TOKEN` (single token shared by every scope) | `.env.example`, `compose.yaml` gateway env |
| MCP endpoint | `/mcp/euler` | study service |
| Prompt bundle | `AGENTS.md`, `SOUL.md`, `IDENTITY.md` | `docker/openclaw/workspace-euler/` |
| Gateway bundle loop | `atlas ada euler turing codd shannon berners` | `docker/openclaw/gateway-entrypoint.sh` |
| Delegation smoke fixture | `euler` case with title and fixture fact | `scripts/smoke_atlas_delegation.py` `COURSE_CASES` |
| Tool policy | own-course writes and assessments; cross-course reads; `personal`/`restricted` blocked | `workspace-euler/AGENTS.md`, study token scope, `atlas-scope-guard` |
| Starter source | `Mathématiques Appliquées à l'IA — Notes de cours` | `evals/euler/sources/mathematiques-appliquees-ia.pdf` |
| Approved cited page | source page published for the starter source | study wiki, `euler.source.*` |
| Quiz and mastery | EULER-only quiz, graded attempt, mastery entry | study quizzes/progress |
| Golden set | `evals/euler/golden-set.yaml` (20 questions) | `make golden-set-check COURSE=euler` |
| Schema change | none | no migration; course was already in the v1 topology |

## TURING replication record

| Setting | TURING value | Where |
|---|---|---|
| Course code | `turing` | `src/atlas/scopes.py`, `frontend/src/api.ts` |
| French title | `Fondements de l'IA et du Machine Learning` | `frontend/src/locales/fr.json` (`courses.turing.title`), ADR-0009 |
| English title | `Foundations of AI and Machine Learning` | `frontend/src/locales/en.json` (`courses.turing.title`), ADR-0009 |
| Tutor | `TURING`, emoji 🤖 | `docker/openclaw.json` `agents.entries.turing`, `workspace-turing/IDENTITY.md` |
| Model env | `OPENCLAW_TURING_MODEL` (default `atlas-reasoning`) | `.env.example`, `compose.yaml` gateway env, `docker/openclaw.json` provider model entry |
| MCP token env | `ATLAS_MCP_TOKEN` (single token shared by every scope) | `.env.example`, `compose.yaml` gateway env |
| MCP endpoint | `/mcp/turing` | study service |
| Prompt bundle | `AGENTS.md`, `SOUL.md`, `IDENTITY.md` | `docker/openclaw/workspace-turing/` |
| Gateway bundle loop | `atlas ada euler turing codd shannon berners` | `docker/openclaw/gateway-entrypoint.sh` |
| Delegation smoke fixture | `turing` case with title and fixture fact | `scripts/smoke_atlas_delegation.py` `COURSE_CASES` |
| Tool policy | own-course writes and assessments; cross-course reads; `personal`/`restricted` blocked | `workspace-turing/AGENTS.md`, study token scope, `atlas-scope-guard` |
| Starter source | `Fondements de l'IA et du Machine Learning — Notes de cours` | `evals/turing/sources/fondements-ia-machine-learning.pdf` |
| Approved cited page | source page published for the starter source | study wiki, `turing.source.*` |
| Quiz and mastery | TURING-only quiz, graded attempt, mastery entry | study quizzes/progress |
| Golden set | `evals/turing/golden-set.yaml` (20 questions) | `make golden-set-check COURSE=turing` |
| Schema change | none | no migration; course was already in the v1 topology |

## CODD replication record

| Setting | CODD value | Where |
|---|---|---|
| Course code | `codd` | `src/atlas/scopes.py`, `frontend/src/api.ts` |
| French title | `Bases de Données SQL & NoSQL` | `frontend/src/locales/fr.json` (`courses.codd.title`), ADR-0009 |
| English title | `SQL & NoSQL Databases` | `frontend/src/locales/en.json` (`courses.codd.title`), ADR-0009 |
| Tutor | `CODD`, emoji 🗄️ | `docker/openclaw.json` `agents.entries.codd`, `workspace-codd/IDENTITY.md` |
| Model env | `OPENCLAW_CODD_MODEL` (default `atlas-reasoning`) | `.env.example`, `compose.yaml` gateway env, `docker/openclaw.json` provider model entry |
| MCP token env | `ATLAS_MCP_TOKEN` (single token shared by every scope) | `.env.example`, `compose.yaml` gateway env |
| MCP endpoint | `/mcp/codd` | study service |
| Prompt bundle | `AGENTS.md`, `SOUL.md`, `IDENTITY.md` | `docker/openclaw/workspace-codd/` |
| Gateway bundle loop | `atlas ada euler turing codd shannon berners` | `docker/openclaw/gateway-entrypoint.sh` |
| Delegation smoke fixture | `codd` case with title and fixture fact | `scripts/smoke_atlas_delegation.py` `COURSE_CASES` |
| Tool policy | own-course writes and assessments; cross-course reads; `personal`/`restricted` blocked | `workspace-codd/AGENTS.md`, study token scope, `atlas-scope-guard` |
| Starter source | `Bases de Données SQL & NoSQL — Notes de cours` | `evals/codd/sources/bases-de-donnees-sql-nosql.pdf` |
| Approved cited page | source page published for the starter source | study wiki, `codd.source.*` |
| Quiz and mastery | CODD-only quiz, graded attempt, mastery entry | study quizzes/progress |
| Golden set | `evals/codd/golden-set.yaml` (20 questions) | `make golden-set-check COURSE=codd` |
| Schema change | none | no migration; course was already in the v1 topology |

## SHANNON replication record

| Setting | SHANNON value | Where |
|---|---|---|
| Course code | `shannon` | `src/atlas/scopes.py`, `frontend/src/api.ts` |
| French title | `Compétence Numérique & Culture IA` | `frontend/src/locales/fr.json` (`courses.shannon.title`), ADR-0009 |
| English title | `Digital Literacy & AI Culture` | `frontend/src/locales/en.json` (`courses.shannon.title`), ADR-0009 |
| Tutor | `SHANNON`, emoji 📡 | `docker/openclaw.json` `agents.entries.shannon`, `workspace-shannon/IDENTITY.md` |
| Model env | `OPENCLAW_SHANNON_MODEL` (default `atlas-reasoning`) | `.env.example`, `compose.yaml` gateway env, `docker/openclaw.json` provider model entry |
| MCP token env | `ATLAS_MCP_TOKEN` (single token shared by every scope) | `.env.example`, `compose.yaml` gateway env |
| MCP endpoint | `/mcp/shannon` | study service |
| Prompt bundle | `AGENTS.md`, `SOUL.md`, `IDENTITY.md` | `docker/openclaw/workspace-shannon/` |
| Gateway bundle loop | `atlas ada euler turing codd shannon berners` | `docker/openclaw/gateway-entrypoint.sh` |
| Delegation smoke fixture | `shannon` case with title and fixture fact | `scripts/smoke_atlas_delegation.py` `COURSE_CASES` |
| Tool policy | own-course writes and assessments; cross-course reads; `personal`/`restricted` blocked | `workspace-shannon/AGENTS.md`, study token scope, `atlas-scope-guard` |
| Starter source | `Compétence Numérique & Culture IA — Notes de cours` | `evals/shannon/sources/competence-numerique-culture-ia.pdf` |
| Approved cited page | source page published for the starter source | study wiki, `shannon.source.*` |
| Quiz and mastery | SHANNON-only quiz, graded attempt, mastery entry | study quizzes/progress |
| Golden set | `evals/shannon/golden-set.yaml` (20 questions) | `make golden-set-check COURSE=shannon` |
| Schema change | none | no migration; course was already in the v1 topology |

## BERNERS replication record

| Setting | BERNERS value | Where |
|---|---|---|
| Course code | `berners` | `src/atlas/scopes.py`, `frontend/src/api.ts` |
| French title | `Développement Web & API REST Hybride` | `frontend/src/locales/fr.json` (`courses.berners.title`), ADR-0009 |
| English title | `Web Development & Hybrid REST APIs` | `frontend/src/locales/en.json` (`courses.berners.title`), ADR-0009 |
| Tutor | `BERNERS`, emoji 🌐 | `docker/openclaw.json` `agents.entries.berners`, `workspace-berners/IDENTITY.md` |
| Model env | `OPENCLAW_BERNERS_MODEL` (default `atlas-reasoning`) | `.env.example`, `compose.yaml` gateway env, `docker/openclaw.json` provider model entry |
| MCP token env | `ATLAS_MCP_TOKEN` (single token shared by every scope) | `.env.example`, `compose.yaml` gateway env |
| MCP endpoint | `/mcp/berners` | study service |
| Prompt bundle | `AGENTS.md`, `SOUL.md`, `IDENTITY.md` | `docker/openclaw/workspace-berners/` |
| Gateway bundle loop | `atlas ada euler turing codd shannon berners` | `docker/openclaw/gateway-entrypoint.sh` |
| Delegation smoke fixture | `berners` case with title and fixture fact | `scripts/smoke_atlas_delegation.py` `COURSE_CASES` |
| Tool policy | own-course writes and assessments; cross-course reads; `personal`/`restricted` blocked | `workspace-berners/AGENTS.md`, study token scope, `atlas-scope-guard` |
| Starter source | `Développement Web & API REST Hybride — Notes de cours` | `evals/berners/sources/developpement-web-api-rest.pdf` |
| Approved cited page | source page published for the starter source | study wiki, `berners.source.*` |
| Quiz and mastery | BERNERS-only quiz, graded attempt, mastery entry | study quizzes/progress |
| Golden set | `evals/berners/golden-set.yaml` (20 questions) | `make golden-set-check COURSE=berners` |
| Schema change | none | no migration; course was already in the v1 topology |

## Checklist

### 1. Course identity

- [ ] The confirmed code is in `COURSE_CODES` and the `Course` literal in
      `src/atlas/scopes.py`; `MCP_SCOPES` still includes it.
- [ ] The frontend course list (`frontend/src/api.ts`,
      `frontend/src/sources.ts`) includes the code.
- [ ] `frontend/src/locales/en.json` and `fr.json` define
      `courses.<code>.title`; the French title is the confirmed one.
- [ ] `docs/adr/0009-confirmed-course-tutor-mapping.md` and `GLOSSARY.md` list
      the code, titles, and tutor.
- [ ] The tutor name and emoji are in `docker/openclaw.json` and
      `workspace-<code>/IDENTITY.md`.

### 2. Agent, model, and scope token

- [ ] `docker/openclaw.json` has one provider model entry and one
      `agents.entries.<code>` entry with its own workspace, `agentDir`, model
      reference, identity, and deny-based tool policy.
- [ ] `ATLAS_MCP_TOKEN` is documented in `.env.example` and passed to the
      gateway by `compose.yaml`; the single token covers every scope, including
      `<code>`. Legacy `ATLAS_<CODE>_MCP_TOKEN` values remain accepted as a
      fallback.
- [ ] `OPENCLAW_<CODE>_MODEL` is documented in `.env.example`, defaulted in
      `compose.yaml`, and resolves to an enabled, tool-capable 9Router model.
- [ ] `workspace-<code>/AGENTS.md`, `SOUL.md`, and `IDENTITY.md` state the course
      title, code, reply-language rule, evidence-before-answer rule, citations,
      the four modes, the ATLAS delegation envelope, and the cross-course write
      boundary. Prompt examples use the course's own material, not another
      course's sources.
- [ ] `docker/openclaw/gateway-entrypoint.sh` includes the code in its
      `for scope in ...` loop so the gateway generates that agent's scoped
      `.mcp.json` bundle.
- [ ] `scripts/smoke_atlas_delegation.py` `COURSE_CASES` has a case with the
      confirmed title and a fixture fact for the delegation smoke.
- [ ] `compose.yaml` mounts `./docker/openclaw/workspace-<code>` read-only.
- [ ] Issue the single internal token once for the deployment, put it in
      `ATLAS_MCP_TOKEN`, and recreate the gateway:

  ```bash
  docker compose run --rm study atlas mcp-token-rotate
  # Put the printed token in ATLAS_MCP_TOKEN.
  docker compose up -d --force-recreate gateway
  docker compose exec -T gateway node dist/index.js agents list
  docker compose exec -T gateway node dist/index.js plugins list
  ```

- [ ] The gateway bundle for the agent points at `/mcp/<code>` with the shared
      internal token and its own tool filter, and the `atlas-scope-guard` plugin
      is enabled.
- [ ] `uv run pytest -q tests/test_openclaw_config.py` passes.

### 3. Sources and approved evidence

- [ ] At least one meaningful course source is uploaded with the confirmed
      course code, a stable title, `kind` (`slides`, `td`, `exam`, `external`,
      or `notes`), and `course` sensitivity.
- [ ] Ingestion reaches `ready`; the source page is published and approved.
- [ ] If a concept page is needed for quiz generation, it is grounded in that
      source's approved evidence and approved through the review flow. Its ID
      uses `<code>.concept.<slug>` with hyphens, not underscores.
- [ ] The source title is unique. Citation checks reject ambiguous titles.

### 4. Cited tutor answer

- [ ] Ask the tutor through `openclaw/<code>` (or through ATLAS delegation) a
      course question answerable from the approved evidence.
- [ ] The answer cites the source title, the page, and an unchanged
      `citation_url`; the URL opens the study source viewer at that page.
- [ ] The answer language matches the latest user message.
- [ ] The study `audit_log` records successful `mcp.tool_call` rows for that
      tutor scope.

### 5. Quiz and mastery

- [ ] Generate a quiz for an approved course concept. Normal quizzes are
      approved automatically; exam-critical quizzes stay in review until a human
      approves every item.
- [ ] Submit one attempt and confirm deterministic grading, per-item feedback,
      citations, and attempt history.
- [ ] `GET /api/progress?course=<code>` or `progress_get` shows the attempt and
      a mastery value/band for the concept.
- [ ] A different course's token cannot read or grade this quiz, and the ATLAS
      token can read progress but cannot generate or grade tutor quizzes.

### 6. Starter golden set

- [ ] Create `evals/<code>/golden-set.yaml` with 20 questions, reference
      answers, key points, citations, difficulty labels, and
      `<code>.concept.<slug>` concept IDs. Key-point `any_of` entries are full
      French or English phrases, never bare single words or substring-prone
      numeric tokens.
- [ ] Keep the source asset under `evals/<code>/sources/` and record its exact
      upload title.
- [ ] Validate against the live stack:

  ```bash
  make golden-set-check COURSE=<code>
  ```

- [ ] Run the manual evaluation and save a baseline:

  ```bash
  make golden-set COURSE=<code>
  ```

- [ ] The report is written under `evals/<code>/runs/` (gitignored) and pins the
      golden-set version/SHA, prompt bundle SHA, model, gateway config, Git
      commit, and harness version.
- [ ] `uv run pytest -q tests/test_golden_set.py tests/test_golden_run.py`
      passes.

### 7. Isolation in both directions

- [ ] The course token cannot read another course's `personal` or `restricted`
      sources or wiki pages, and the other token cannot read this course's
      private material.
- [ ] The course token cannot write another course's wiki pages, proposals, or
      reviews; the other token cannot write this course's.
- [ ] Quiz, progress, mastery, and review reads are limited to the owning course
      (ATLAS excepted for reads).
- [ ] The scope guard blocks the same calls at the gateway, not only in the
      study service.
- [ ] `uv run pytest -q tests/test_mcp.py tests/test_mcp_write.py tests/test_mcp_quiz_progress.py`
      passes.

### 8. No schema change

- [ ] No new table, column, enum, or migration was needed. The course code was
      already part of the v1 fixed topology and its check constraint.
- [ ] `git diff -- migrations/` is empty for a replication that only uses an
      existing course code.
- [ ] If a genuinely new course were added beyond the confirmed six, treat the
      check constraints and the `Course` literal as a schema-and-configuration
      decision, not a copy-paste step.

## EULER verification performed

The EULER replication was verified against the local Compose stack on
2026-12-14. The source, approved page, quiz, graded attempt, mastery entry,
golden-set reference checks, and bidirectional isolation probes are recorded in
the ticket close-out at `.scratch/atlas/issues/27-replicate-euler.md`.

## TURING, CODD, SHANNON, and BERNERS verification performed

The four remaining courses were verified against the local Compose stack on
2026-12-14. Each course ingested its synthetic starter source to `ready`, its
source wiki page (`<code>.source.*`) was published and approved, a cited
concept page (`<code>.concept.*`) was authored through `wiki_apply` and
approved with resolved evidence, the tutor answered a course question through
the gateway with the source title, page, and an unchanged `citation_url`, a
quiz was generated, graded, and reflected in mastery, and
`make golden-set-check COURSE=<code>` matched every reference citation.
Bidirectional quiz, progress, mastery, and cross-course wiki-write isolation
was probed live for every ordered pair of the six courses; private source,
wiki-page, review, and proposal isolation is covered by all-six unit tests. The
IDs, answers, attempts, and mastery values are recorded in the ticket close-out
at `.scratch/atlas/issues/28-replicate-remaining-courses.md`. No migration or
schema change was made.
