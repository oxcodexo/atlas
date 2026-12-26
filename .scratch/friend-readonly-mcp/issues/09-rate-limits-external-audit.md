# 09: Per-key rate limits and complete external MCP audit trail

**What to build:** Every external MCP request is rate-limited per friend key across direct keys and all OAuth tokens for that key, answers 429 with `Retry-After` when exhausted, and is recorded in the audit trail with enough identity to reconstruct who called what without leaking credentials.

**Blocked by:** 08 (OAuth client registration and real-client compatibility)

**Status:** ready-for-agent

- [ ] A configurable per-key request budget (default burst around 60 requests per minute, configurable via settings/env and documented) applies to all external `/mcp` traffic for one key and is shared across the direct key and every OAuth connection/token for that key.
- [ ] Requests over the limit receive 429 with `Retry-After` before tool execution; limit denials are audited; the budget does not affect existing internal `/mcp/{scope}` owner endpoints or other keys.
- [ ] Every external tool call is audited with key label/identity, OAuth client identity when present (absent for direct key calls), tool name, success/error status, and stable error code; hidden-tool, scope-denied, sensitivity-denied, and rate-limit denials are audited consistently.
- [ ] Audit details and logs never contain API key secrets, OAuth access or refresh tokens, authorization codes, client secrets, or hidden content snippets; failed authentication reveals nothing to the caller.
- [ ] Audit events consistently cover external authentication failures and key/OAuth lifecycle events (creation, update, revocation, authorization/consent denial, token issuance, refresh, reuse detection, connection revocation, registration), and audit failures never change tool outcomes.
- [ ] Tests verify shared per-key budgets across direct and multiple OAuth connections, refill and 429 behavior, `Retry-After`, audit contents and identities, non-secret guarantees, and unchanged internal owner MCP audit and behavior.
