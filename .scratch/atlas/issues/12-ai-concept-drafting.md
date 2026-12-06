# 12: AI concept drafting from evidence

**What to build:** From approved source pages and their evidence, the system drafts a concept page in the request language, falling back to the user's UI language, with preserved source-language technical terms, citations, provenance, and draft status. The draft goes through review, and only approval makes it canonical.

**Blocked by:** 02 (Model doctor), 04 (UI language and localized diagnostics), 09 (Source pages and evidence), 10 (Embeddings and hybrid retrieval), 11 (Review queue and approval).

**Status:** ready-for-agent

- [ ] The student can request a concept page for a topic and receive a draft in the request language, falling back to the account's UI language, with quoted evidence and technical terms preserved in their original language.
- [ ] Every claim carries evidence; drafts with missing or invalid citations are rejected or flagged before entering review.
- [ ] The draft is `ai_generated: true`, `status: draft`, and enters the appropriate normal or exam-critical review tier.
- [ ] Approval commits the page and updates indexes; rejection keeps it out of canonical search and retrieval.
- [ ] The page links its concepts and tags and appears in the course index.
- [ ] A router failure preserves the draft state and reports a clear error.
- [ ] Tests use a fake model and fixture evidence and prove that an uncited page cannot be approved.
