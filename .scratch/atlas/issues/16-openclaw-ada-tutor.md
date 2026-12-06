# 16: OpenClaw and ADA tutor cited answer

**What to build:** The first real tutor works end-to-end for ADA's Programmation Python & Structures de Données. OpenClaw uses 9Router, the ADA agent reads the wiki and sources through its MCP scope, and it answers a course question in the language of the request with preserved source-language terms and a citation that opens the exact source page in the study app.

**Blocked by:** 03 (ADA ingestion and page viewer), 10 (Embeddings and hybrid retrieval), 13 (MCP read surface and scoped tokens), 15 (MCP write surface).

**Status:** ready-for-agent

- [ ] OpenClaw is configured with a custom OpenAI-compatible provider pointing at 9Router.
- [ ] The ADA agent has its own workspace, system prompt, model assignment, tool policy, MCP scope, and session.
- [ ] The tutor mirrors the language of the latest user message on every reply, preserves technical terms and quoted evidence in their original language, and cites source, page, and a working viewer link.
- [ ] When the request language is ambiguous, the tutor reads the account language through `user_profile` and falls back to it; the request language always wins when it is clear.
- [ ] A missing-evidence question produces an explicit gap statement rather than an invented answer.
- [ ] External research is labelled `external`; the agent has no shell, config, or host tools.
- [ ] The agent path cannot retrieve personal or restricted content; a restricted fixture proves the boundary.
- [ ] Agent, model, tools, and citation activity are auditable.
- [ ] A Control UI smoke test with a fixture ADA source produces a cited answer, and a router/tool failure is visible and retryable.
