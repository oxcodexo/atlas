# ADR-0006: Provenance, draft status, and tiered review

- Status: Accepted
- Date: 2026-12-05

## Context

Course material, external references, student notes, and model-written
summaries will coexist in one wiki. A model-written explanation of an official
slide is neither purely official nor purely invented. Treating all text as
equally trustworthy would let hallucinated content become canonical; treating
all model output as untrusted would make the system too slow to use.

## Decision

Record three independent dimensions on every wiki page:

- `origin` — where the knowledge comes from: `official`, `external`,
  `student`, `ai`, or `mixed`.
- `ai_generated` — whether a model wrote the page text.
- `status` — `draft`, `approved`, or `deprecated`.

Evidence is separate: each claim links to source, page, quote, and bbox. The UI
shows provenance badges (`Officiel`, `Externe`, `Notes`, `IA`, `Brouillon`,
`Approuvé`) so the dimensions are visible without opening frontmatter.

Review tiers:

- **Auto-approved:** source pages (near-verbatim extracts, `ai_generated:
  false`) and practice quiz items that pass validation. These keep provenance
  and an AI-generated badge where applicable.
- **Normal review:** AI-written concept and synthesis pages, and pages whose
  evidence is incomplete or ambiguous. AI-written concept, synthesis, and
  report pages require at least one valid evidence record before approval.
- **Exam-critical review:** exam simulations, items tied to exam-critical
  concepts, and pages explicitly marked exam-critical. These require human
  approval and at least one official or external evidence record; an AI page
  cannot be the sole evidence.

Approved pages are canonical. Agents cannot overwrite them silently:
`wiki_propose` creates a diff and a review item, and the page stays unchanged
until a human approves. Rejected items stay out of canonical retrieval; the
author can revise and resubmit. Decisions are audited.

Every write commits to Git with actor, page, and status, and runs `wiki_lint`.

## Consequences

- AI output can be useful immediately as a draft without becoming canonical by
  accident.
- The review queue is the human control point; high-stakes material gets more
  scrutiny than routine notes.
- A page can be official in origin and AI-generated in authorship, which is the
  common and useful case.
- Source pages remain cheap to ingest; concept and synthesis pages carry the
  review cost.
- Canonical retrieval can prefer approved and official evidence without hiding
  drafts entirely.

## Alternatives considered

- **Single `trusted` flag:** rejected; it cannot distinguish official source
  from model summary from student note.
- **Approve every AI page immediately:** rejected; hallucinated content would
  become canonical.
- **Human review for everything:** rejected; it would stall ingestion and
  practice quizzes.
