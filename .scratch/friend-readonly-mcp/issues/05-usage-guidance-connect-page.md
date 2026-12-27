# 05: Agent usage guidance, MCP prompt, and public connect page

**What to build:** Friends and their agents get clear, copyable guidance for using the read-only MCP server: an MCP prompt template loadable inside the client, a copyable prompt block in the owner's key workflow, and a public unauthenticated `/connect` page with per-client setup steps for ChatGPT, Claude, Claude Code, OpenCode, Grok, and generic bearer-header clients.

**Blocked by:** 04 (Public read-only friend MCP endpoint with direct bearer keys)

**Status:** done

- [x] The MCP server advertises a prompts capability with an `atlas_usage` prompt template returning complete agent guidance (tool names, approved read-only scope, no writes/personal data/quizzes, citation expectations, handling missing courses or pages); prompt retrieval works over the friend endpoint and contains no secrets.
- [x] Server instructions, the `atlas_usage` prompt, and the copyable prompt are generated from one authoritative guidance text so tool names, scope, and citation expectations cannot drift.
- [x] The owner key creation/result flow in Settings shows a copyable prompt and connection block alongside the once-only secret, with copy controls and no secrets inside the prompt text itself.
- [x] Public `https://study.<base>/connect` is readable without login, renders setup steps for ChatGPT web custom connectors/OAuth, Claude connectors, Claude Code, OpenCode, Grok clients, and generic `Authorization: Bearer` header clients, shows the configured public MCP URL and the copyable prompt, and reveals no keys, tokens, or owner data.
- [x] The help page and owner UI explain the API-key-via-OAuth consent model (paste the key once per connection), warn that widening scopes requires reauthorization, and warn that revoking a key ends all connections; owner-facing copy follows the existing English/French language behavior.
- [x] MCP prompt tests and Playwright e2e cover `atlas_usage`, copyable prompt presence and consistency with server instructions, unauthenticated `/connect` rendering, all client setup sections, and absence of secrets.

## Comments

- Implementation commit: `b0d0e57`
- Merge commit: `8a48e82`
- Verification on the ticket branch: full `pytest` 683 passed; full Playwright suite 76 passed; ruff check/format and mypy passed; frontend build (locale check and tsc) passed.
- Test database was a local PostgreSQL 17 + pgvector (no Docker on this host), not the testcontainers image.
- Client setup steps on `/connect` were not tried against live ChatGPT, Claude, Claude Code, OpenCode, or Grok clients. OAuth steps depend on ticket 06.
