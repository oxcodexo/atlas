# 18: Quiz generation and validation

**What to build:** The student can generate a practice quiz from approved course knowledge. Items are grounded in evidence, validated before use, and clearly marked as AI-generated; broken or uncited items never reach the quiz runner.

**Blocked by:** 04 (UI language and localized diagnostics), 10 (Embeddings and hybrid retrieval), 11 (Review queue and approval).

**Status:** ready-for-agent

- [ ] The student can request a multiple-choice or numeric quiz for a course and concept set.
- [ ] Generation uses approved wiki pages and evidence and returns prompt, choices, answer key, rationale, difficulty, concept IDs, and citations.
- [ ] Generated items use the request language, falling back to the account's UI language; quoted evidence and technical terms keep their original language.
- [ ] Validation rejects invalid schema, inconsistent answer keys, missing citations, duplicate stems, and uncovered concepts; retries at most twice.
- [ ] Valid practice items auto-approve with an AI-generated badge; exam-critical items go to human review.
- [ ] The quiz list and detail views show provenance, citations, difficulty, and status.
- [ ] A router or validation failure preserves the draft and reports a clear error.
- [ ] Tests use a fake model and cover valid, invalid, duplicate, uncited, and retry-exhausted cases.
