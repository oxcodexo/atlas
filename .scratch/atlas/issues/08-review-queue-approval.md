# 08: Review queue and approval

**What to build:** A human review queue for AI-written pages, proposed changes, and exam-critical material. The student sees a diff, approves or rejects it, and the decision becomes a Git commit and an audit record; approved pages cannot be silently overwritten.

**Blocked by:** 05 (Wiki foundation), 06 (Source pages and evidence).

**Status:** ready-for-agent

- [ ] Review items support wiki pages, quiz items, and exam simulations, with normal or exam-critical tier, status, requester, assignee, and decision.
- [ ] The queue UI filters by tier and status and shows a diff between the proposed and current page.
- [ ] Approval updates frontmatter/status and commits to Git; rejection leaves the approved page unchanged and keeps the draft out of canonical retrieval.
- [ ] Exam-critical approval requires at least one official or external evidence record and explains the block when evidence is missing.
- [ ] Agents and normal edits cannot overwrite an approved page; a proposal creates a review item instead.
- [ ] Reviewer, decision, timestamp, and reason are audited.
- [ ] A seeded draft can be approved end-to-end in the UI for demonstration.
