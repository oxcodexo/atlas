# 16: OpenClaw and ADA tutor cited answer

**What to build:** The first real tutor works end-to-end for ADA's Programmation Python & Structures de Données. OpenClaw uses 9Router, the ADA agent reads the wiki and sources through its MCP scope, and it answers a course question in the language of the request with preserved source-language terms and a citation that opens the exact source page in the study app.

**Blocked by:** 03 (ADA ingestion and page viewer), 10 (Embeddings and hybrid retrieval), 13 (MCP read surface and scoped tokens), 15 (MCP write surface).

**Status:** done

- [x] OpenClaw is configured with a custom OpenAI-compatible provider pointing at 9Router.
- [x] The ADA agent has its own workspace, system prompt, model assignment, tool policy, MCP scope, and session.
- [x] The tutor mirrors the language of the latest user message on every reply, preserves technical terms and quoted evidence in their original language, and cites source, page, and a working viewer link.
- [x] When the request language is ambiguous, the tutor reads the account language through `user_profile` and falls back to it; the request language always wins when it is clear.
- [x] A missing-evidence question produces an explicit gap statement rather than an invented answer.
- [x] External research is labelled `external`; the agent has no shell, config, or host tools.
- [x] The agent path cannot retrieve personal or restricted content; a restricted fixture proves the boundary.
- [x] Agent, model, tools, and citation activity are auditable.
- [x] A Control UI smoke test with a fixture ADA source produces a cited answer, and a router/tool failure is visible and retryable.

## Comments

Completed in `3b9c565` (tutor, config, MCP audit, smoke scripts) and
`d69470e` (review fixes: sanitized audit targets, authenticated viewer check,
agent-path restricted check, source-term preservation, conservative model
budget, shared gateway client).

Verification:

- `uv run pytest`: 236 passed.
- `make lint`: ruff and frontend typecheck passed.
- `make typecheck`: mypy and frontend typecheck passed.
- `docker compose exec -T gateway node dist/index.js config validate`: valid.
- `make smoke-ada`: passed end to end with
  `OPENCLAW_ADA_MODEL=gemini/gemini-3.1-flash-lite-preview` (a local override;
  `.env.example` and compose keep `atlas-reasoning` as the default). The API
  smoke proved French and English cited answers, preserved French source
  evidence, `user_profile` language fallback for a formula, an explicit gap
  statement, restricted-source blocks through both the scoped MCP token and the
  agent, a visible missing-model 404 with a successful retry, and audit rows for
  the agent run, resolved model, 8 MCP calls, 3 citation reads, 2 blocked
  restricted reads, and the profile fallback. The Playwright Control UI smoke
  produced a cited answer and opened the authenticated viewer at the cited page.
- Contract tests cover the 9Router provider, ADA's isolated workspace and
  session directory, minimal tool policy with shell/fs/UI/host groups denied,
  the read/write `atlas-ada` scope, audit configuration, external-label prompt
  rules, and the compose secret/model wiring.
