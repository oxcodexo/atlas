# 19: Short-answer rubric grading

**What to build:** The student can answer open questions in writing and receive rubric-based feedback with citations. Low-confidence grades go to human review instead of being presented as authoritative.

**Blocked by:** 08 (Review queue and approval), 16 (Quiz runner and deterministic grading), 17 (Mastery and progress dashboard).

**Status:** ready-for-agent

- [ ] Short-answer items store a prompt, rubric, reference answer, concepts, and evidence.
- [ ] A judge model scores the answer against the rubric and returns criterion-level feedback with citations.
- [ ] High-confidence scores update mastery; low-confidence scores create a review item and do not silently update mastery.
- [ ] The UI supports writing and reviewing a short answer and shows the rubric feedback.
- [ ] Validation rejects items with a missing rubric or missing evidence.
- [ ] Tests use a fake judge for high- and low-confidence paths and cover review routing.
