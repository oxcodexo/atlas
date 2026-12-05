# 12: MCP write surface

**What to build:** Agents can file drafts, propose changes to approved pages, and request review through MCP, but only inside their own course scope. ATLAS can write cross-course syntheses; no agent can overwrite an approved page directly.

**Blocked by:** 08 (Review queue and approval), 10 (MCP read surface and scoped tokens).

**Status:** ready-for-agent

- [ ] `wiki_apply`, `wiki_propose`, `review_submit`, and `review_status` are exposed with stable schemas.
- [ ] A tutor token can write only its own course; an ATLAS token can write only synthesis pages; cross-course writes are forbidden.
- [ ] `wiki_apply` creates or updates a draft and commits it with actor, page, and status.
- [ ] `wiki_propose` creates a diff and a review item without changing the approved page.
- [ ] `review_submit` creates a tiered review item; `review_status` reports its state.
- [ ] All writes are audited and appear in Git history.
- [ ] Contract tests cover scope isolation, approved-page protection, diffs, review submission, and error shapes.
