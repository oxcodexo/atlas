# 09: AI concept drafting from evidence

**What to build:** From approved source pages and their evidence, the system drafts a French-first concept page with preserved English technical terms, citations, provenance, and draft status. The draft goes through review, and only approval makes it canonical.

**Blocked by:** 02 (Model doctor), 06 (Source pages and evidence), 07 (Embeddings and hybrid retrieval), 08 (Review queue and approval).

**Status:** ready-for-agent

- [ ] The student can request a concept page for a topic and receive a French-first draft with English technical terms preserved.
- [ ] Every claim carries evidence; drafts with missing or invalid citations are rejected or flagged before entering review.
- [ ] The draft is `ai_generated: true`, `status: draft`, and enters the appropriate normal or exam-critical review tier.
- [ ] Approval commits the page and updates indexes; rejection keeps it out of canonical search and retrieval.
- [ ] The page links its concepts and tags and appears in the course index.
- [ ] A router failure preserves the draft state and reports a clear error.
- [ ] Tests use a fake model and fixture evidence and prove that an uncited page cannot be approved.
