# 04: Approvals in ATLAS chat

**What to build:** ATLAS becomes the primary approval path. It reads a pending item, explains the proposal and evidence, asks for a decision in chat, and records that decision through a dedicated ATLAS-only tool. The Approvals page remains the full-diff fallback.

**Blocked by:** 01 (ATLAS chat UI tool policy), 03 (study-app shell, merged System, and Approvals page).

**Status:** ready-for-agent

- [ ] A new `review_decide` MCP tool accepts **Approve**, **Reject**, or **Request changes**, with an optional reason, and returns the updated review item.
- [ ] `review_decide` is available only through the ATLAS token; tutor tokens are rejected even if they borrow the ATLAS prefix.
- [ ] The decision path reuses the existing rules: a reason is required for Reject and Request changes, evidence gates block approval when unsatisfied, and the decision, actor, timestamp, and reason are audited.
- [ ] The scope guard treats `review_decide` as an ATLAS-only write and blocks unknown agents and non-ATLAS callers fail-closed.
- [ ] The gateway exposes `review_decide` to ATLAS only and does not add it to any tutor bundle.
- [ ] ATLAS reads the item through the existing review read tool, summarizes the proposal, current content, proposed content, diff, evidence, and audit trail, then asks through the structured question tool.
- [ ] ATLAS links complex or exam-critical items to the full Approvals page when the chat summary is not enough.
- [ ] ATLAS mentions pending approvals when asked about quizzes or progress; there is no unsolicited push or daily cron notification.
- [ ] README and operations document `review_decide` and the ATLAS-only approval path.
- [ ] Contract, scope-guard, and prompt tests cover approval, rejection with a reason, request changes with a reason, evidence-gate failure, non-ATLAS rejection, unknown-agent rejection, and audit output.
