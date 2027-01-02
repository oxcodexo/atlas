# ADR-0019: Single internal MCP token with path-scope enforcement

- Status: Accepted
- Date: 2027-01-02
- Amends: ADR-0005 (per-scope MCP token isolation), ADR-0012 (scoped MCP bundles and a gateway write guard), ADR-0013 (prefix-bound assessment reads at the gateway), ADR-0015 (chat-first study loop)

## Context

The seven per-scope internal MCP tokens (`ATLAS_ATLAS_MCP_TOKEN`,
`ATLAS_ADA_MCP_TOKEN`, and one per tutor) made routine operations noisy: setup
and rotation required seven commands and seven `.env` values, and the owner had
no way to manage the internal credential from the Study app. Friend API keys
already had a single owner-managed lifecycle and Settings UI.

The security requirements remain:

- Public friend MCP at exact `/mcp` stays read-only and separate from internal
  `/mcp/{scope}` endpoints.
- A course tutor must not write another course or read another course's
  assessments.
- ATLAS-only operations (`review_decide`, `quiz_progress_save`) must remain
  ATLAS-only.
- Internal `/mcp/{scope}` endpoints must stay unreachable through Caddy.
- Per-scope tokens and existing `.env` files should keep working during
  migration where practical.

## Decision

Replace the seven internal tokens with one owner/internal bearer token stored in
`mcp_tokens` under the reserved scope `owner` (migration
`0025_internal_mcp_token`):

- The token is accepted on every valid `/mcp/{scope}` path. The path scope is
  always the effective tool scope passed to the handlers, never `owner` or
  `all`.
- Legacy per-scope rows remain valid and keep their old exact-path matching.
  The gateway entrypoint uses `ATLAS_MCP_TOKEN` when set and falls back to the
  legacy `ATLAS_<SCOPE>_MCP_TOKEN` values otherwise.
- Issue/rotation is one command: `atlas mcp-token-rotate` (defaults to all
  scopes), with `mcp-token-status` and `mcp-token-revoke`. Rotation and
  revocation commit immediately, store only SHA-256, print the secret once, and
  write an `mcp_token.rotate` / `mcp_token.revoke` audit row.
- The owner can list status, rotate, and revoke the token from the owner-only
  Settings section through `/api/internal-mcp-token`, protected by session and
  CSRF exactly like friend keys. The plaintext is returned only once on rotate.
- The gateway still writes one bundle per workspace, each with its own
  `/mcp/{scope}` URL and tool filter. `atlas-scope-guard` remains the
  agent-identity boundary that blocks borrowing another prefix for writes,
  assessment reads, and ATLAS-only operations.
- `revoked_at` is added to `mcp_tokens`; downgrading removes the owner row and
  any revoked legacy row so a revoked credential cannot be resurrected.

## Consequences

- One command and one `.env` value cover all seven internal endpoints; Settings
  can manage the token without shell access.
- The Study service enforces the path scope on every tool call, so a request to
  `/mcp/ada` still cannot write EULER data and cannot call `review_decide` or
  `quiz_progress_save`.
- The single token no longer identifies which agent is calling. If the gateway
  scope guard were removed or bypassed, a caller holding the owner token could
  choose another valid `/mcp/{scope}` path; the scope guard is therefore
  required for agent-identity isolation. This tradeoff is deliberate and
  documented rather than claiming the token remains a second per-agent boundary.
- The public friend boundary is unchanged: friend keys and OAuth tokens are
  rejected by internal endpoints, internal tokens are rejected by exact `/mcp`,
  and Caddy continues to expose only exact `/mcp` on the public MCP host.
- A leaked owner token is broader than a leaked tutor token. Operators should
  rotate it immediately after suspected exposure and recreate the gateway with
  the new value.

## Alternatives considered

- **Keep seven tokens and only add a Settings UI:** rejected; the request is a
  single token issuable and rotatable in one command.
- **Use one token with no path scoping and rely on prompts:** rejected; prompts
  are not a security boundary. Path-scope handler checks and the scope guard
  remain.
- **Make the token itself the effective scope (`all`):** rejected; handlers
  require a concrete course or `atlas` scope and must never accept a wildcard.
- **Add an unsigned agent header per bundle:** rejected; it would be static per
  prefix, not per calling agent, and would add complexity without a security
  boundary.
