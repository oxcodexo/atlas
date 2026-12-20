# ATLAS — Local-first multi-agent study system

Status: ready-for-agent
Feature: atlas
Date: 2026-12-05
Milestone: ADA end-to-end, then replicate to the other five courses

## Problem Statement

A CIID student works with six courses whose material arrives as French and English slides, TD/exercise sheets, past exams, and personal notes. Generic chat assistants can explain a topic, but they do not know which statement came from an official slide, which came from an external reference, and which was invented by the model. They lose the thread across sessions, cannot reliably generate quizzes grounded in the course, and do not track what the student has actually mastered.

The student needs one local-first study system that can ingest the real course material, build an interconnected and cited knowledge base, tutor in the language of the request (English by default, French optional) while preserving source-language technical terms, generate exercises and quizzes from approved material, and show progress and knowledge gaps. Course content may be sent to cloud models, but personal data, keys, and credentials must stay on the student's machine. The system must run locally, be reachable only through localhost for now, and remain small enough to maintain.

## Solution

ATLAS is a single-host Docker Compose stack with two surfaces:

- **OpenClaw Control UI** for agent chat and delegation.
- **A React study app** for ingestion, source viewing, the wiki, review, quizzes, and progress.

A **Python study service** owns the domain: sources, chunks, the Markdown wiki, review, quizzes, mastery, jobs, and audit. **PostgreSQL with pgvector** provides relational state, full-text search, and vector search. **OpenClaw Gateway** runs seven isolated agents: **ATLAS** (Study Manager) and six course tutors (**ADA**, **EULER**, **TURING**, **CODD**, **SHANNON**, **BERNERS**). **9Router** is the only path to chat and embedding models. **Docling** performs local document conversion by default, with **LlamaParse** as an optional, key- and setting-gated fallback for pages that convert poorly.

The first milestone takes **ADA** from upload to a cited wiki page, a cited tutor answer, a graded quiz, and an updated mastery estimate. The same pipeline is then replicated for the other five courses.

### Course topology

| Agent | Role | Course (French UI) | Course (English UI) |
|---|---|---|---|
| ATLAS | Study Manager | All courses | All courses |
| EULER | Tutor | Mathématiques Appliquées à l'IA | Applied Mathematics for AI |
| TURING | Tutor | Fondements de l'IA et du Machine Learning | Foundations of AI and Machine Learning |
| CODD | Tutor | Bases de Données SQL & NoSQL | SQL & NoSQL Databases |
| SHANNON | Tutor | Compétence Numérique & Culture IA | Digital Literacy & AI Culture |
| BERNERS | Tutor | Développement Web & API REST Hybride | Web Development & Hybrid REST APIs |
| ADA | Tutor | Programmation Python & Structures de Données | Python Programming & Data Structures |

The course code remains the stable slug (`ada`, `euler`, `turing`, `codd`, `shannon`, `berners`) used for scopes, wiki namespaces, and citations. Display titles are presentation only and follow the active UI language, so a title change does not rename stored data.

## User Stories

**Foundations**

1. As the student, I want the study app to start in English and let me switch to French for my account, so that the interface matches how I read while source text, quotes, and filenames stay in their original language.
2. As the student, I want a settings page for safe ingestion options with explicit save and reset, showing effective, default, and source values, so that I can change behavior without editing environment files or restarting the stack.
3. As the student, I want to see and filter each source by file format as well as pedagogical kind, so that a TD PDF, a slide deck, and an exam scan are distinguishable.

**Setup and operations**

4. As the student, I want `docker compose up` to bring up the whole stack, so that I can start studying without assembling services by hand.
5. As the student, I want a system page that reports database, router, agent, worker, disk, backup, and version health, so that I can see what is broken before I start a study session.
6. As the student, I want a model doctor that verifies 9Router chat, tool calling, JSON output, embeddings, and embedding dimension, so that I know the stack can actually run before I ingest material.
7. As the student, I want secrets stored in a local `.env` and Docker secrets rather than Git while non-secret runtime settings live in the app, so that keys and passwords never leave my machine and safe ingestion options stay editable.
8. As the student, I want every service bound to localhost, so that nothing is exposed on my network by accident.
9. As the student, I want scheduled database, wiki, and source backups with a tested restore procedure, so that a disk failure does not destroy my study history.
10. As the student, I want pinned image versions and no automatic updates, so that a working stack does not break overnight.
11. As the student, I want structured logs with secrets redacted and a local audit trail, so that I can debug agent and review activity safely.

**Ingestion**

12. As the student, I want to upload or drop a PDF, DOCX, PPTX, Markdown, or image and tag it with course, document type, sensitivity, and title, so that the system knows what the file is, what pedagogical role it plays, and where it may be sent; the file format is derived automatically.
13. As the student, I want Docling to convert each page into text, tables, formulas, page numbers, and bounding boxes, so that citations can point to the exact place in the source.
14. As the student, I want poorly converted or scanned pages to fall back to LlamaParse when a key is configured and the fallback setting is enabled, with the engine recorded per page, so that French scans do not silently become empty pages.
15. As the student, I want raw sources to be immutable and versioned by content hash, so that old citations remain valid when a file is replaced.
16. As the student, I want page-level chunks with French and English full-text indexes plus embeddings, so that search works across the way the course actually writes.
17. As the student, I want ingestion to run as a visible, retryable job, so that a failure does not require re-uploading the file or restarting the stack.
18. As the student, I want a source viewer that opens the cited page and highlights the quoted bounding box, so that I can verify a claim in context.
19. As the student, I want to mark a source as `course`, `personal`, or `restricted`, so that sensitive material is handled differently from course material.
20. As the student, I want personal and restricted material to stay local and never enter embeddings, agent prompts, or MCP retrieval, so that private content cannot leak to a cloud provider.

**Wiki**

21. As the student, I want an interconnected wiki of source, concept, synthesis, report, and note pages stored as Markdown with YAML frontmatter, so that the knowledge base is readable, portable, and versioned.
22. As the student, I want every page to show its origin, whether it was AI-generated, its review status, and its evidence, so that I can tell official course material from external references, my own notes, and model-written summaries.
23. As the student, I want AI-written concept and synthesis pages to remain drafts until I approve them, so that model output never becomes canonical by accident.
24. As the student, I want approved pages to be protected from silent agent overwrites, with changes arriving as proposals and diffs, so that my review decisions are respected.
25. As the student, I want every wiki write committed to Git with actor, page, and status, so that I can inspect history and revert a bad change.
26. As the student, I want indexes, course indexes, a write log, and a schema document maintained automatically, so that both people and agents can navigate the wiki.
27. As the student, I want a review queue with normal and exam-critical tiers, so that exam-relevant claims get more scrutiny than routine notes.
28. As the student, I want wiki lint to flag broken links, missing evidence, orphan pages, invalid frontmatter, and stale drafts on every write and on demand, so that the knowledge base does not rot.
29. As the student, I want search results ranked with approved, official, and exam-relevant pages above drafts, so that the most trustworthy material surfaces first.
30. As the student, I want citations to resolve to a source, page, quote, and bounding box, so that every claim can be checked.
31. As the student, I want to create and edit my own notes with `student` origin, so that my own understanding is part of the knowledge base without being confused with official material.

**Agents and tutoring**

32. As the student, I want ATLAS to identify the course behind my question and delegate to the right tutor, so that I do not have to choose an agent manually.
33. As the student, I want tutors to answer in the language of my request, keep source-language technical terms, and cite course evidence in a consistent format, so that explanations match the way I study.
34. As the student, I want tutors to say when the evidence is missing instead of inventing an answer, so that I know when to trust the response.
35. As the student, I want tutors to explain concepts step by step and solve problems with visible reasoning, so that I can learn the method rather than copy an answer.
36. As the student, I want tutors to research external academic sources when course material is insufficient, with the result marked `external`, so that the distinction from official material remains visible.
37. As the student, I want to file a useful tutor answer as a draft synthesis, so that good explanations become reviewable knowledge instead of disappearing into chat.
38. As the student, I want each agent to have its own workspace, prompt, model, and tool policy, so that one course cannot corrupt another and each tutor can be tuned independently.
39. As the student, I want agents to be unable to write outside their course scope, so that delegation and prompting mistakes cannot damage another course's wiki.
40. As the student, I want chat in OpenClaw Control UI with citation links that open the React source viewer, so that I can move from an explanation to the exact slide in one click.
41. As the student, I want to see which agent and model answered and which tools were used, so that I can diagnose a bad or uncited response.

**Assessment and progress**

42. As the student, I want quizzes generated from approved wiki pages and their evidence in my request language, falling back to my UI language, so that practice reflects the reviewed course knowledge and reads naturally without translating quoted evidence.
43. As the student, I want multiple-choice and numeric questions first, with code questions later, so that the core loop ships before the sandbox does.
44. As the student, I want every generated item validated for schema, answer-key consistency, citations, duplicates, and concept coverage, so that broken items do not reach me.
45. As the student, I want practice quizzes to auto-approve after validation, with an AI-generated badge, so that practice is fast while remaining honest about its origin.
46. As the student, I want exam simulations and exam-critical items to require human review, so that high-stakes practice is held to a higher standard.
47. As the student, I want deterministic grading for multiple-choice and numeric items, so that scores are reproducible.
48. As the student, I want code exercises graded in a sandbox with hidden tests and no network, so that I can practice without exposing my machine.
49. As the student, I want short-answer questions graded by a rubric and a judge model later, with low-confidence results sent to review, so that open-ended practice remains possible without blind trust.
50. As the student, I want feedback and citations for each answer, so that a wrong answer teaches me something.
51. As the student, I want every attempt recorded with answer, score, duration, item, and concept IDs, so that progress is based on evidence.
52. As the student, I want a mastery estimate per concept with confidence and a weak/developing/strong band, so that I know what to study next.
53. As the student, I want mastery to decay slowly when a concept has not been practiced, so that stale knowledge is not shown as current.
54. As the student, I want a concept heatmap, weak concepts, recent attempts, citation coverage, review backlog, and suggested next actions, so that I can plan a session quickly.
55. As the student, I want flashcards with FSRS scheduling later, behind a feature flag, so that spaced repetition can be added once a review habit exists without redesigning the schema.

**Quality and resilience**

56. As the student, I want a 20-question ADA golden set with reference answers and citations, so that model or prompt changes can be measured instead of guessed.
57. As the student, I want to run the golden set and see answer accuracy, citation validity, tool use, and latency, so that I can compare configurations.
58. As the student, I want clear failures and saved drafts when 9Router is unavailable, so that a provider outage does not lose my work or silently degrade answer quality.
59. As the student, I want search to fall back to full-text only and say so when embeddings fail, so that I can still find material and know the result is degraded.

**Security and access**

60. As the student, I want a local login with Argon2id hashing, a secure session cookie, CSRF protection, and rate limiting, so that the study app is not open to anyone who reaches the port.
61. As the student, I want seven scoped MCP bearer tokens, one per agent, so that each agent can only read and write what its role allows.
62. As the student, I want agents to have no shell, config, or host-access tools, so that prompt injection cannot turn a tutor into a host operator.
63. As the student, I want to reach the stack over Tailscale later with no public ports, so that I can study from another device without exposing it to the internet.

## Implementation Decisions

### Domain vocabulary

The spec uses the following terms consistently. They seed `GLOSSARY.md` in Phase 0.

| Term | Meaning |
|---|---|
| **ATLAS** | The Study Manager agent. Reads all courses, writes only cross-course syntheses, sees all progress, and delegates tutoring work. |
| **Course** | One of the six curriculum areas, identified by a stable code (`ada`, `euler`, `turing`, `codd`, `shannon`, `berners`) and localized display titles; see the course topology table. |
| **Tutor** | One of six course agents: ADA, EULER, TURING, CODD, SHANNON, BERNERS. Each owns the course mapped in the course topology table; reads all courses, writes only its own course, and owns that course's quizzes and progress. |
| **Source** | An immutable uploaded artifact (slides, TD, exam, external reference, student note) with course, pedagogical kind, sensitivity, media type, SHA-256, format derived from that media type, and version. |
| **Pedagogical kind** | The document's role: `slides`, `td`, `exam`, `external`, or `notes`. It is not the file format. |
| **Format** | The derived presentation format (`pdf`, `docx`, `pptx`, `md`, `image`, `other`) from the stored media type. It is displayed and filterable but never a user-editable upload field. |
| **UI language** | The account's interface language: `en` by default, `fr` optional. It never applies to source text, quotes, filenames, user-entered source titles, or citation snippets. |
| **Request language** | The language of the student's latest message. Generated content and agent replies follow it, falling back to the UI language; quoted evidence stays in its original language. |
| **Runtime setting** | A non-secret, allowlisted ingestion option stored in `system_config`; database override > environment > code default. |
| **Source page** | One page of a source after conversion, with engine, extracted text/Markdown, quality score, page number, and bounding boxes. |
| **Chunk** | The retrieval unit derived from a source page, at most ~800 tokens with ~100 tokens of overlap, carrying page/bbox, a French and English full-text vector, and optionally an embedding. |
| **Evidence** | A citation record linking a wiki claim or quiz item to a source, page, quote, and bounding box. |
| **Wiki page** | A Markdown file with YAML frontmatter. One page per concept, source, synthesis, report, or note. The wiki is the source of truth; the database indexes it. |
| **Origin** | Where knowledge comes from: `official`, `external`, `student`, `ai`, or `mixed`. |
| **AI-generated** | Whether the page text was written by a model. Independent of origin. |
| **Status** | Review state: `draft`, `approved`, or `deprecated`. |
| **Review item** | A queued human decision on a wiki page, quiz item, or exam simulation, with tier `normal` or `exam-critical`. |
| **Scope** | One of seven authorization boundaries (`atlas` plus six course slugs), each with its own MCP token and write rules. |
| **Mastery** | A Beta posterior per concept derived from quiz evidence, with confidence and a weak/developing/strong band. |
| **Attempt** | One student submission to a generated quiz, with per-item answers, scores, feedback, citations, duration, and item/concept IDs. |
| **Golden set** | Twenty ADA questions with reference answers and citations, used as an evaluation harness, not a CI test. |
| **Sensitivity** | `course` content may go to cloud providers; `personal` and `restricted` content stays local. |

### Language policy

- **UI language** — The study app starts in English. Each account has `users.language` (`en` default, `fr` optional) and switches it from `/settings`. The active language controls chrome, navigation, dates, file sizes, course display titles, status and stage labels, provenance badges, API errors, health details, and doctor summaries.
- **Source fidelity** — Source text, Markdown, quotes, filenames, user-entered source titles, and citation snippets are never machine-translated. A French quote stays French in the English UI, and an English technical term stays English in the French UI.
- **Generated content** — Concept pages, syntheses, quiz items, and rubric feedback are written in the request language when one is discernible, otherwise in the user's UI language. Quoted evidence and technical terms keep their original language.
- **Agents** — ATLAS and every tutor mirror the language of the latest user message on each reply. When the request is linguistically ambiguous, the agent reads the account's UI language through the `user_profile` MCP tool. Agents never translate quoted evidence.
- **Diagnostics** — User-facing backend text is a stable code plus parameters and an English fallback message. The frontend translates the code from its catalogs and falls back to the message. Job stages are stored as stable codes; raw exception text such as `job.last_error` remains technical and is disclosed separately.
- **Scope** — This policy covers the study app, generated content, and agent replies. The OpenClaw Control UI remains its own surface and is not reimplemented or localized in v1.
- **English course titles** — The English UI uses the presentation titles in the course topology table; the French UI uses the official French titles. Course codes never change.

### System topology and runtime

The production stack is one Compose project with these services:

- **gateway** — OpenClaw Gateway, exposed only on `127.0.0.1:18789` (Control UI) and `127.0.0.1:18790` (widget sandbox).
- **router** — 9Router, exposed only on `127.0.0.1:20128`.
- **study** — FastAPI application and API, exposed only on `127.0.0.1:8000`; serves the built React SPA in production.
- **worker** — the same Python image as `study`, running the Postgres-backed job consumer.
- **db** — PostgreSQL with the pgvector extension, internal to the `data` network.
- **sandbox** — the code runner, added in Phase 5, internal to the `sandbox` network, with no internet access.

The React app is the primary study surface. OpenClaw Control UI remains the chat surface; the study app deep-links to it for a course conversation and receives citation links back. No OpenClaw plugin UI is built in v1 because the plugin APIs are experimental and would add a second frontend.

The study service owns all domain state and policy. OpenClaw owns agent sessions and delegation. 9Router owns provider access. Agents reach the study service only through MCP; they do not query Postgres directly.

The worker uses a Postgres job table with `FOR UPDATE SKIP LOCKED`, bounded retries, exponential backoff, and a dead-letter status. No Redis or separate queue service is introduced in v1. Ingestion concurrency is one job at a time on the 16 GB host.

### Data model

The database holds relational state and indexes; the wiki remains the source of truth for page content.

- **Users and sessions** — a single local user account, Argon2id password hash, per-account UI language (`en` default, `fr` optional), server-side sessions that can be revoked.
- **Sources** — course, pedagogical kind, sensitivity, title, filename, media type, SHA-256, version, status, created/archived timestamps. The display format is derived from the media type at serialization and is not stored. A changed file creates a new version; old versions remain readable for citations.
- **Source pages** — source, page number, engine (`docling` or `llamaparse`), Markdown, plain text, quality score, language, bounding boxes.
- **Chunks** — source, page, bbox, text, content hash, French and English `tsvector`, embedding plus embedding model and dimension.
- **Wiki index** — page ID, course, type, title, origin, AI-generated flag, status, path, content hash, updated timestamp. It mirrors the Markdown and is rebuilt from it.
- **Wiki links and evidence** — page-to-page links, and page-to-source evidence with quote and bbox.
- **Concepts and concept edges** — concept IDs, course, labels, and prerequisite edges.
- **Mastery** — per user and concept: alpha, beta, last evidence timestamp, and derived band.
- **Quiz items and attempts** — item type, prompt, choices, answer key, rationale, difficulty, concept IDs, evidence, status; attempts with answer, score, feedback, duration, and timestamps.
- **Review items** — kind, target, tier, status, requester, assignee, decision, timestamps.
- **Jobs** — kind, payload, status, attempts, error, progress, stage code, timestamps. The stage is a stable code translated by the UI; raw error text stays technical.
- **System config** — namespaced key/value settings, including the allowlisted runtime ingestion options. Database values override environment defaults; secrets are never stored here, and model assignments remain doctor-owned and are not exposed by the settings API.
- **Audit log and usage** — actor, action, target, timestamp; model, tokens, latency, and estimated cost per call where available.

Course codes are `ada`, `euler`, `turing`, `codd`, `shannon`, and `berners`, mapped to the localized display titles in the course topology table. The code is the stable identifier for scopes, wiki namespaces, and citations; the tutor name is the agent persona.

### Source kind and format

`kind` is the pedagogical role of the uploaded document: `slides`, `td`, `exam`, `external`, or `notes`. `format` is the file presentation derived from `media_type`: `pdf`, `docx`, `pptx`, `md`, `image`, or `other`. The two are independent: a TD can be a PDF or a DOCX, and a slide deck can be a PPTX or a PDF export.

The upload form labels `kind` as “Document type” / “Type de document” and does not ask for a format. Sources and search show both as badges and allow filtering by either. One shared helper computes the format so the Sources page, search, and API cannot disagree. There is no migration and no new stored column.

### Wiki contract and provenance

Each wiki page is Markdown with YAML frontmatter conforming to `atlas/wiki/v1`:

```yaml
---
schema: atlas/wiki/v1
id: ada.concept.recursion
course: ADA
type: concept
title: Récursion
origin: official
ai_generated: true
status: draft
reviewed_by: null
reviewed_at: null
sources:
  - source_id: ada-s04
    page: 12
    quote: "Une fonction récursive s'appelle elle-même..."
    bbox: [0.12, 0.34, 0.88, 0.56]
concepts: [ada.concept.functions]
tags: [python, recursion]
---
```

`origin` records where the knowledge comes from. `ai_generated` records who wrote the page. `status` records the review decision. The three are independent: an AI-written summary of official slides is `origin: official`, `ai_generated: true`, `status: draft`.

Rules:

- Source pages are near-verbatim extracts and auto-approve as `official` or `external` with `ai_generated: false`.
- Concept, synthesis, and report pages written by a model are `ai_generated: true` and `status: draft` until a human approves them. They are written in the request language, falling back to the user's UI language; quoted evidence and technical terms keep their original language.
- Exam-critical claims require at least one official or external evidence record. An AI page cannot be the sole evidence for an exam-critical claim.
- Approved pages are canonical. Agents cannot overwrite them; `wiki_propose` creates a diff and a review item.
- Every write commits to Git with actor, page, and status. Root indexes, course indexes, the write log, and the schema document are updated in the same commit.
- `wiki_lint` runs on every write and on demand. Weekly automated lint is deferred.
- The wiki layout is course-namespaced with `concepts/`, `sources/`, and `syntheses/` collections, plus root index, course indexes, write log, and schema document.

### Review and provenance tiers

- **Auto-approved:** source pages, and practice quiz items that pass validation. These still carry provenance and an AI-generated badge where applicable.
- **Normal review:** AI-written concept and synthesis pages, and any non-exam-critical page whose evidence is incomplete or ambiguous.
- **Exam-critical review:** exam simulations, quiz items tied to exam-critical concepts, and any page explicitly marked exam-critical. These require human approval and official/external evidence.

A rejected review item stays out of canonical retrieval. The author can revise and resubmit. Review decisions are audited.

### Retrieval and citations

- Agents read the wiki index and course index before searching.
- `wiki_search` and `source_search` combine PostgreSQL full-text search (`french` and `english` configurations) with pgvector cosine similarity, fused with reciprocal rank fusion.
- Ranking boosts approved pages, official/external evidence, exam relevance, and recency. Drafts remain visible but rank lower.
- Sensitivity filtering happens before ranking. `personal` and `restricted` content is excluded from agent retrieval and from embeddings.
- Embeddings are cached by content hash. If the embedding call fails, search degrades to full-text only and the response says it is degraded.
- The embedding model and dimension are pinned in configuration after the model doctor runs. A model change triggers a re-embed job; the old index remains usable until the new one is complete.
- Citations carry source ID, page, quote, bbox, and a URL based on `PUBLIC_BASE_URL`. The React source viewer opens the page and highlights the bbox.

### MCP surface and scope isolation

The study service exposes Streamable HTTP MCP endpoints at `/mcp/{scope}`. Each of the seven scopes has its own bearer token; tokens are stored hashed at rest.

| Tool | Purpose | Read scope | Write scope |
|---|---|---|---|
| `wiki_index` | Read root and course indexes | all | — |
| `wiki_search` | Search wiki pages | all | — |
| `wiki_get` | Read a wiki page | all | — |
| `wiki_apply` | Create or update a draft | — | own course; ATLAS only `syntheses/` |
| `wiki_propose` | Propose a change to an approved page | — | own course |
| `wiki_lint` | Report broken links, missing evidence, orphans | all | — |
| `source_search` | Search chunks | all | — |
| `source_get_page` | Read a source page and bbox | all | — |
| `user_profile` | Read the account UI language for agent fallback | all | — |
| `quiz_generate` | Generate a quiz | — | own course |
| `quiz_get` | Read a quiz | own course | — |
| `quiz_grade` | Grade an attempt | — | own course |
| `progress_get` | Read course progress | own course; ATLAS all | — |
| `mastery_get` | Read concept mastery | own course; ATLAS all | — |
| `review_submit` | Request review | own scope | own scope |
| `review_status` | Track review | own scope | — |
| `sandbox_run` | Run a registered code exercise | — | own course, Phase 5 |

The server derives the allowed course from the token and enforces it on every write. The model cannot claim another scope. OpenClaw agents receive only their own MCP server prefix. `user_profile` returns only the account's UI language; it is the fallback when a chat request is linguistically ambiguous. `exec`, shell, browser-control, and config tools are denied to all agents; external web research is allowed through a read-only search/fetch tool and is marked `external`.

MCP errors are structured and stable: validation error, forbidden scope, not found, conflict, unsupported, sensitivity blocked, and internal error.

### Agent topology and tutoring flow

- **ATLAS** — coordinator. Reads all courses, writes only cross-course syntheses, sees all progress, submits review items, and delegates.
- **Six tutors** — one per course. Read all courses, write only their own, generate and grade their own quizzes, and read their own progress.
- Each agent has its own workspace, system prompt, model assignment, tool policy, and sessions.
- ATLAS delegates to a tutor with `{course, question, mode: explain|solve|quiz|review, context}`. Tutors do not delegate further in v1.
- Model assignments are configuration, not hard-coded. The doctor must confirm that the chosen model supports tool calling and structured output.

Tutoring flow:

1. ATLAS receives the question, identifies the course, and delegates.
2. The tutor calls `wiki_index`, then `wiki_search`, then `wiki_get`.
3. If evidence is insufficient, the tutor calls `source_search` and `source_get_page`.
4. The tutor answers in the language of the latest user message, falls back to the account UI language when the request is ambiguous, preserves source-language technical terms, and cites evidence with source, page, and link.
5. If evidence is still missing, the tutor says so rather than inventing. External research is labelled `external`.
6. The student may ask the tutor to file the answer as a draft synthesis via `wiki_apply`; it enters the review queue.
7. Chat remains in OpenClaw Control UI. Citation links open the React source viewer with page and bbox.

### Ingestion pipeline

1. Upload records course, pedagogical kind (`slides`, `td`, `exam`, `external`, `notes`), sensitivity, title, and optional source URL/license; the file is hashed and stored immutably, and its display format is derived from the media type.
2. A `source.ingest` job converts the file with Docling into page-level Markdown, text, tables, formulas, page numbers, and bounding boxes.
3. Each page passes a quality gate: text length, language detection, and scan confidence. Failed pages go to LlamaParse only when `LLAMA_CLOUD_API_KEY` is set, the LlamaParse fallback setting is enabled, and sensitivity is `course`; the engine used is recorded per page.
4. Text is chunked by page or section at ~800 tokens with ~100 overlap. Chunks store source, page, bbox, content hash, French and English full-text vectors, and embeddings when the source is `course`.
5. Personal and restricted sources are converted locally and indexed for the owner's local search, but are never embedded through 9Router, never returned by MCP, and never placed in an agent prompt.
6. The source viewer shows the original page, the extracted text, the quote, and the highlighted bbox.
7. Re-ingesting a changed file creates a new source version. Archiving a source hides it from new searches but keeps old citations resolvable.
8. Failures are visible in the job list with error details and a retry action; exhausted retries become dead-letter jobs.

### Assessment and mastery

Quiz types: multiple-choice, numeric, short answer, and code. The core loop ships multiple-choice and numeric; code arrives with the sandbox in Phase 5; rubric-graded short answers follow once the loop is stable.

Generation:

1. Retrieve approved wiki pages and evidence for the requested concepts.
2. Call 9Router with a strict JSON schema: prompt, choices, answer key, rationale, difficulty, concept IDs, and evidence citations. The prompt asks for the request language, falling back to the user's UI language; quoted evidence and technical terms stay in their original language.
3. Validate schema, answer-key consistency, citation presence, duplicate stems, and concept coverage. Retry with validation errors up to twice.
4. Store the item as `draft`. Practice items auto-approve after validation and keep an AI-generated badge. Exam simulations and exam-critical items go to human review.

Grading:

- Multiple-choice and numeric: deterministic.
- Code: sandboxed pytest with hidden tests, no network, read-only root, non-root user, tmpfs, and CPU/memory/time/pids limits. Only registered exercises can run.
- Short answer: rubric plus judge model, with low-confidence results sent to human review.
- Every attempt stores each item's answer, score, feedback, duration, item,
  and concept IDs.

Mastery:

- Prior `Beta(2, 2)` per concept.
- Item score `s` in `[0, 1]`, weighted by difficulty.
- Update `alpha += w * s`, `beta += w * (1 - s)`.
- Decay toward the prior with a 30-day half-life when a concept has not been practiced.
- Confidence comes from the posterior variance; bands are weak `< 0.4`, developing `0.4–0.7`, strong `> 0.7`.
- Prerequisites are displayed but mastery is not propagated along edges in v1.
- FSRS scheduling is behind a feature flag; the schema is ready, but there is no scheduling UI in v1.

Progress views: concept heatmap, weak concepts, recent attempts, citation coverage, review backlog, and suggested next. No daily plan or reminders in v1.

### Study app API and UI

API groups, all under the authenticated study app:

- **Auth** — login, logout, current session.
- **Sources** — list, upload, get, page content, re-ingest, archive.
- **Search** — combined wiki and source search with filters.
- **Wiki** — list, get, create/update draft, approve, deprecate, propose change.
- **Review** — list, approve, reject, request changes.
- **Quizzes** — generate, get, submit attempt, list attempts.
- **Progress** — overview, concept detail, attempt history.
- **System** — health, model doctor, jobs, audit, usage.
- **Settings** — profile language and the allowlisted runtime ingestion settings.
- **MCP** — Streamable HTTP at `/mcp/{scope}` with bearer authentication.

The API is documented with OpenAPI. Job progress is polled in v1; server-sent events are a later optimization. All user-facing API errors have a stable code, parameter details, and an English fallback message; the UI translates the code and falls back to the message.

UI routes:

- `/login`
- `/` — dashboard: weak concepts, review backlog, recent activity, system warnings.
- `/sources` and `/sources/:id` — upload, job status, kind and format badges, format filter, source viewer with page and bbox.
- `/wiki` and `/wiki/:id` — browse, search, read, edit notes, approve or propose.
- `/review` — queue by tier, diff view.
- `/quizzes` and `/quizzes/:id` — generate, take, review feedback and citations.
- `/progress` — heatmap, weak concepts, attempts, suggested next.
- `/system` — health, model doctor, jobs, audit, backups.
- `/settings` — profile language and the allowlisted runtime ingestion settings.

The UI is English by default with a per-user French option. It preserves source text, quotes, filenames, user-entered source titles, and technical terms in their original language, and shows localized provenance badges (English: `Official`, `External`, `Notes`, `AI`, `Draft`, `Approved`). Chat is a deep link to OpenClaw Control UI, not a reimplementation.

### Security, privacy, and operations

**Ports:** only `127.0.0.1:18789` (OpenClaw Control UI), `127.0.0.1:18790` (widget sandbox), `127.0.0.1:20128` (9Router), and `127.0.0.1:8000` (study app). No public ports.

**Networks:** `edge` for gateway, router, and study; `data` for study, worker, and db; `sandbox` for study and the runner. The runner has no internet. Postgres is not exposed to the host.

**Sensitivity matrix:**

| Sensitivity | Local storage | Docling (local) | 9Router chat | 9Router embeddings | LlamaParse | OpenClaw agents | Study UI |
|---|---|---|---|---|---|---|---|
| `course` | yes | yes | yes | yes | yes, if key set and fallback enabled | yes | yes |
| `personal` | yes | yes | no | no | no | no | yes, owner only |
| `restricted` | yes | yes | no | no | no | no | yes, owner only |

**Authentication:** one local account; Argon2id password hash; HttpOnly, SameSite=Lax session cookie; CSRF token on state-changing requests; login rate limiting; server-side session revocation.

**Secrets:** local `.env` with mode `600` plus Docker secrets where practical. Postgres password, study secret key, seven MCP tokens, gateway token, router credentials, and optional LlamaParse key stay local. MCP tokens are stored hashed. Logs redact secrets.

**9Router:** the only model and embedding path. Subscription OAuth and free providers are allowed; no credential scraping, cookie extraction, or provider browser automation is built. There is no second router and no paid core. The dashboard is loopback-only. The model doctor tests chat, tool calling, JSON output, embeddings, and dimension; failures are explicit and never silently routed elsewhere.

**Sandbox:** dedicated runner image, no network, read-only root, tmpfs, non-root, CPU/memory/time/pids limits, registered exercises only. The Docker socket is mounted only in the runner, never in the study service or gateway.

**Backups:** daily `pg_dump`, wiki Git bundle, and restic-encrypted sources and configuration. Retention: 7 daily, 4 weekly, 3 monthly. A restore script is tested as part of Phase 5.

**Monitoring:** `/health` and `/system` cover database, router, model doctor, embedding dimension, jobs, disk, last backup, and versions. JSON logs redact secrets. Audit and usage tables record agent writes, reviews, model calls, tokens, latency, and estimated cost where available.

**Pinning:** image digests, OpenClaw version, and 9Router version are pinned. Custom plugin UI is disabled. No auto-updates.

**Remote access later:** Tailscale Serve on the tailnet, no public ports, secure cookies, trusted proxy headers. OpenClaw Control UI gets the same treatment. Tailscale automation is out of scope for the first slice; the deployment notes must not require a redesign.

### Configuration and failure handling

Required configuration includes database URL, study secret key, gateway token, 9Router base URL and key, public base URL, embedding model and dimension, default chat model, per-agent model assignments, and the seven MCP tokens. Secrets and deployment values come from the environment or Docker secrets; model assignments are doctor-owned. None of these are editable from the settings UI.

A small allowlist of non-secret ingestion options is editable at `/settings`:

| Setting | Key | Default | Constraint |
|---|---|---|---|
| Formula enrichment | `settings.ingestion.formula_enrichment` | `true` | boolean |
| LlamaParse fallback enabled | `settings.ingestion.llamaparse_fallback_enabled` | `true` | boolean |
| Quality threshold | `settings.ingestion.quality_threshold` | `0.5` | `0.0`–`1.0` |

Resolution is database override > environment value > code default. Writes validate the whole section and are atomic. Each value reports its effective value, code default, reset value, and source. Reset deletes the database override. An invalid stored override is ignored with a warning and falls back to the next source.

The worker resolves the effective settings at ingestion job start and snapshots them in the job payload. The snapshot is passed to the converter and LlamaParse client, so a saved change applies to the next job without a restart, while a running or retried job keeps its captured values.

Secrets, database credentials, API keys, provider URLs, ports, image digests, and model assignments are never exposed or edited through the settings API or page. Model assignments remain doctor-owned for now.

Configuration is validated at boot; missing required values fail fast with a clear message. The model doctor is runnable from the CLI and from `/system`.

Failure behavior:

- Router unavailable: the request fails clearly, the draft is saved, and the UI offers retry. No silent model fallback.
- Embedding unavailable: search degrades to full-text and says so.
- Docling page failure: LlamaParse if configured, enabled, and allowed; otherwise the page is marked failed and a review item is created.
- Quiz validation failure after retries: the item stays draft and a review item is created.
- Job failure: bounded retries, then dead-letter with the error preserved.
- Migration failure: fail fast; no destructive automatic migration.

### Delivery sequence

| Phase | Deliverable | Exit criteria |
|---|---|---|
| 0 | ADRs, glossary, Compose skeleton, Postgres schema and migrations, FastAPI and React shells, auth, health, OpenClaw and 9Router smoke test, model doctor | Stack starts, login works, doctor reports chat/tool/JSON/embedding status, migrations apply |
| 1 | One ADA deck ingested, Docling pages, chunks, embeddings, hybrid search, source viewer | Page-level citations resolve with bbox; search works in French and English; degraded mode is visible |
| 2 | Wiki schema, Git writes, indexes, lint, MCP tools, review queue, one approved concept page | One AI concept page drafted, reviewed, approved, and committed; scope enforcement tested |
| 3 | ADA prompt and tool policy, ATLAS delegation, one cited tutor answer | One answer in OpenClaw Control UI cites a real source page and opens it in the study app |
| 4 | One quiz, React runner, attempt recording, mastery update, progress card | Five-question quiz scored; mastery and confidence update; progress view reflects the attempt |
| 5 | All ADA sources, concept map, 20-question golden set, code runner, backups, Tailscale, replication to other courses | Golden set runs; restore succeeds; code runner is isolated; second course reuses the pipeline without schema changes |

**Foundations before Phase 1:** Tickets 04–06 (UI language and localized diagnostics, runtime ingestion settings, source format visibility) land after the walking skeleton and before chunking/search. They are prerequisites for the search filters and for every later UI and generated-content ticket.

**First-slice acceptance:**

- `docker compose up` brings the stack up green on a clean machine.
- One ADA PDF is ingested with page-level text and citations.
- One wiki page is drafted by an agent, approved by the student, and committed to Git.
- One tutor answer cites a real ADA source page and the citation opens the correct page and bbox.
- One five-question quiz is scored and updates mastery.
- The study app starts in English; French can be selected per user; source text, quotes, filenames, and citation snippets remain in their original language.
- One allowlisted ingestion setting is changed in `/settings` and applies to the next ingestion without a restart.
- Sources show pedagogical kind and file format separately, with a format filter.
- No public ports are open; secrets are not in Git; personal/restricted content never reaches 9Router.

## Testing Decisions

A good test asserts externally observable behavior through a public seam. Tests must not lock down private helpers, SQL text, prompt wording, or React component internals. A test that would still pass after a legitimate refactor is preferred.

**Primary seam:** the study service's HTTP API and MCP tools against a real PostgreSQL database. 9Router and OpenClaw are faked at their HTTP boundaries. This keeps tests deterministic while exercising the actual schema, migrations, authorization, and job flow.

**Secondary seam:** a small Playwright suite for the study app golden path plus language, settings, and format regressions. It runs against the built SPA served by the study service, with the same fake router and a test database. Browser tests assert stable test IDs where copy is language-sensitive.

**What is not a separate seam:** internal Python services, SQL queries, prompt templates, and individual React components. They are covered through the API, MCP, and the browser smoke. Unit tests are added only when a specific bug is cheaper to pin at a lower level.

**Contract tests:**

- MCP tool listing, input/output schemas, structured errors, and scope enforcement.
- A token for one course cannot read or write another course's private data; writes outside the token scope return a forbidden error.
- `personal` and `restricted` chunks never appear in MCP results and never reach the fake 9Router.
- Wiki approval changes status and creates a Git commit; a proposed change to an approved page creates a review item and does not overwrite the page.
- Citation resolution returns source, page, quote, and bbox for a known fixture.
- Quiz generation rejects invalid schemas, inconsistent answer keys, missing citations, duplicate stems, and uncovered concepts; it retries at most twice.
- Grading is deterministic for multiple-choice and numeric items; mastery updates match the Beta model and decay rule.
- Auth, CSRF, session revocation, and login rate limiting behave through the API.
- The account language defaults to `en`, changes through the API, persists across sessions, and rejects unsupported values. Switching language leaves source text, quotes, filenames, and citation snippets byte-identical.
- API errors, health details, doctor summaries, and job stages carry stable codes and parameters; every emitted code has a catalog entry in both locales and falls back to its English message.
- Runtime settings resolve in database > environment > code order, reset cleanly, reject invalid sections atomically, never expose secrets or model assignments, and are snapshotted per ingestion job.
- Source format derives correctly for every supported media type, appears in source and search results, and filters consistently between the Sources page and search.

**Fixtures and fakes:**

- Small, synthesized PDF, DOCX, PPTX, Markdown, and image fixtures with known text and page numbers, plus one French scan fixture for the fallback path.
- A fake 9Router implementing chat, tool-call, JSON, and embedding endpoints with configurable failures, deterministic vectors, and a record of received content for sensitivity assertions.
- A fake LlamaParse for fallback tests.
- A real PostgreSQL instance via testcontainers or a dedicated Compose test service; the same migrations run in tests and production.
- Real Docling on the tiny fixtures. Docling tests may be marked slow; the fallback and downstream tests use the fixture output.

**Browser tests:** login, upload an ADA fixture, wait for ingestion, open the source at the cited page with bbox, change the UI language and verify source content is unchanged, save and reset an ingestion setting, filter sources by format, approve a drafted concept page, take a five-question quiz, and see mastery and confidence change. Chat itself is not automated in v1 because it lives in OpenClaw Control UI; its behavior is covered by MCP contract tests and the golden set.

**Golden set:** a 20-question ADA evaluation harness with reference answers and citations. It runs manually or on demand after model or prompt changes and reports answer accuracy, citation validity, tool use, latency, and failures. It is not a pass/fail CI test, because provider output is not deterministic.

**Prior art:** the repository is greenfield, so the first tests establish the convention. The expected stack is pytest with httpx against the ASGI app, testcontainers for PostgreSQL, and Playwright for the browser suite. The testing approach is documented alongside the first implementation.

## Out of Scope

- Full content, prompts, and golden sets for the five courses after ADA; only the shared pipeline and configuration hooks are built.
- OpenClaw plugin UI and any second frontend.
- Local LLM inference, offline chat, or a fallback model endpoint. 9Router is the only path.
- Paid model tiers, a second router, credential scraping, cookie extraction, or provider browser automation.
- FSRS scheduling and review UI; only the schema and feature flag are prepared.
- Daily study plans, reminders, notifications, and automated weekly wiki lint; lint on write and on demand is included.
- Public internet exposure and automated Tailscale provisioning; the deployment notes and security model are included, the remote rollout is later.
- Multi-user accounts, sharing, collaboration, and mobile native apps.
- Audio/video ingestion, handwriting recognition beyond Docling or LlamaParse, and custom OCR model training.
- Automatic propagation of mastery along prerequisite edges.
- Exam calendar, deadline tracking, and grade prediction.
- Locales beyond English and French; machine translation of source text, quotes, filenames, user-entered source titles, or citation snippets; localization of the OpenClaw Control UI; and user-editable secrets, database credentials, API keys, provider URLs, ports, image digests, or model assignments.
- Fine-tuning, custom model hosting, and analytics beyond local usage and audit records.

## Further Notes

**Risks and assumptions:**

- 9Router tool calling, JSON reliability, and embedding availability are the largest technical risks. Mitigations are the model doctor, validated generation, bounded retries, saved drafts, and full-text fallback. There is deliberately no model fallback endpoint.
- Subscription OAuth through 9Router carries account and terms-of-service risk. Credentials stay local, and the system does not scrape or automate provider logins. This risk is accepted for course content.
- Free providers may retain or train on course material. That is accepted for `course` content only; `personal` and `restricted` content never leaves the machine.
- Docling may struggle with French scans. LlamaParse is the page-level fallback when configured, enabled, and allowed.
- Hallucinated wiki content is mitigated by evidence, draft status, tiered review, lint, and the golden set, not by trusting a model.
- The stack has several moving parts. The thin ADA slice keeps feedback early; breadth comes only after the loop works.
- Translation drift between the English and French catalogs is mitigated by a key-parity check in the build and English fallbacks for missing or unknown codes.
- Runtime settings drift between the study and worker processes is mitigated by one shared resolution module, explicit compose forwarding, and a per-job snapshot.
- 16 GB of RAM is sufficient with cloud embeddings and one ingestion job at a time. No local tutoring model is planned.
- OpenClaw plugin APIs are experimental. The design avoids them except for the
  narrow `atlas-scope-guard` write guard required because OpenClaw merges
  workspace MCP bundles; ADR-0012 records that deviation. Versions are pinned and
  MCP remains the stable boundary.

**Open questions to resolve in Phase 0:**

- The ADA source files are not yet in the repository. Ingestion cannot start until at least one deck, TD, or exam is provided.
- The 9Router model IDs, tool-calling support, JSON reliability, embedding model, and embedding dimension must be measured by the doctor before the embedding schema is pinned.
- The 20-question ADA golden set needs reference answers, citations, and difficulty labels from the student.
- The subscription OAuth path must be reviewed against the relevant provider terms before it is enabled by default.
- The pgvector version and HNSW index parameters will be chosen after the embedding dimension is known.

**ADRs to write in Phase 0:**

- Local-first single-host Compose topology.
- Python-owned Markdown wiki as the source of truth.
- PostgreSQL with pgvector and full-text hybrid retrieval.
- 9Router as the sole model and embedding gateway.
- Per-scope MCP token isolation.
- Provenance, draft status, and tiered review.
- Beta mastery with FSRS deferred.
- Two-surface UI: study app plus OpenClaw Control UI.

ADR-0010 (language policy) and ADR-0011 (runtime settings allowlist) extend these decisions.

**Assumptions confirmed by the student:** 9Router exposes at least one tool-capable chat model and one embedding model; chat stays in OpenClaw for v1; AI wiki pages require human approval; practice quizzes auto-approve after validation; the student provides the ADA files and helps label the golden set; the six course titles and tutor mapping are confirmed in the course topology table.
