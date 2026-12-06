# 22: Short-answer rubric grading

**What to build:** The student can answer open questions in writing and receive rubric-based feedback with citations. Low-confidence grades go to human review instead of being presented as authoritative.

**Blocked by:** 04 (UI language and localized diagnostics), 11 (Review queue and approval), 19 (Quiz runner and deterministic grading), 20 (Mastery and progress dashboard).

**Status:** ready-for-agent

- [ ] Short-answer items store a prompt, rubric, reference answer, concepts, and evidence.
- [ ] A judge model scores the answer against the rubric and returns criterion-level feedback in the request language, falling back to the account UI language, with citations; quoted evidence stays in its original language.
- [ ] High-confidence scores update mastery; low-confidence scores create a review item and do not silently update mastery.
- [ ] The UI supports writing and reviewing a short answer and shows the rubric feedback.
- [ ] Validation rejects items with a missing rubric or missing evidence.
- [ ] Tests use a fake judge for high- and low-confidence paths and cover review routing.
