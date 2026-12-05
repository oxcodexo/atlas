# 16: Quiz runner and deterministic grading

**What to build:** The student can take a generated quiz in the study app, submit answers, and receive a deterministic score with feedback and citations. Every attempt is stored with the evidence needed for mastery.

**Blocked by:** 15 (Quiz generation and validation).

**Status:** ready-for-agent

- [ ] A quiz can be started from the study app and shows questions one at a time or as a list.
- [ ] Multiple-choice and numeric answers are graded deterministically with no model call.
- [ ] Feedback shows correct or incorrect, the rationale, and the supporting citation.
- [ ] Attempts store answers, score, duration, item IDs, and concept IDs; multiple attempts are timestamped.
- [ ] The AI-generated badge and quiz provenance remain visible while taking the quiz.
- [ ] Tests cover correct, incorrect, partial numeric, and invalid submissions, plus attempt persistence.
