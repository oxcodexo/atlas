# ADR-0012: Scoped MCP bundles and a gateway write guard

- Status: Accepted; amended 2026-12-12 by ADR-0013 (assessment reads are prefix-bound), 2026-12-15 by ADR-0015 (ATLAS-only review_decide and quiz_progress_save writes), and 2027-01-02 by ADR-0019 (single internal MCP token with path-scope enforcement)
- Date: 2026-12-11
- Amends: ADR-0005 (per-scope MCP token isolation)

## Context

ADR-0005 assumed each OpenClaw agent could be configured with only its own MCP
server prefix. The pinned gateway (`2026.9.4`) does not support that isolation:

- A global `mcp.servers` entry is visible to every agent.
- Denying another agent's prefix in an agent's tool policy is inherited by a
  spawned child as `inheritedToolDeny`; when ATLAS denies `atlas-ada__*`, the
  ADA child loses its own MCP tools.
- Per-session `toolOverrides.mcpServers` requires `operator.admin`, is not
  applied automatically to dynamically created sessions, and is not copied to
  spawned children.
- Workspace bundles are merged across every enabled workspace in the gateway
  registry. Giving each workspace only its own `.mcp.json` therefore scopes the
  tokens but does not hide the other prefixes: every agent sees and can select
  every `atlas-<scope>__*` tool.
- The MCP HTTP transport sends only configured static headers; the study
  service cannot identify the calling agent from the connection.
- The study token remains the authoritative write boundary. A tutor token can
  only write its own course, and the ATLAS token can only write syntheses.

Without an additional layer, one agent could borrow another agent's write tool
and token prefix. The study service would accept the write because the borrowed
token is valid for that course.

## Decision

Use workspace-scoped MCP bundles plus a `before_tool_call` gateway hook:

- `docker/openclaw/gateway-entrypoint.sh` copies the versioned prompts into the
  state volume and writes one `.mcp.json` per workspace containing only that
  scope's token. The files live in the state volume, never in the repository.
- The plugin ids are unique (`atlas-mcp-<scope>`) and each is enabled in
  `docker/openclaw.json`, because OpenClaw rejects duplicate ids across agent
  workspaces.
- Reads stay cross-course: OpenClaw merges the bundles, and every agent may call
  every read tool. This is intentional, matching ADR-0005's broad-read rule.
- `atlas-scope-guard` (`docker/openclaw/plugin-scope-guard`) registers a
  `before_tool_call` hook. It parses `atlas-<scope>__<tool>`, allows reads, and
  allows `wiki_apply`, `wiki_propose`, and `review_submit` only when `<scope>`
  equals the caller's `ctx.agentId`. Assessment reads are similarly prefix-bound
  (ADR-0013); `review_decide` and `quiz_progress_save` are ATLAS-only writes
  (ADR-0015). The hook fails closed when the agent id is missing and returns a
  clear `blockReason` otherwise.
- The study token scope remains the second enforcement layer: even if the hook
  were bypassed or removed, a token cannot write another course.
- `openclaw` (gateway/config) is explicitly denied for every agent alongside
  the host tool groups.

This deliberately uses the OpenClaw plugin API, which the spec calls
experimental. The dependency is contained in one small CommonJS hook, pinned to
the gateway version, and covered by contract tests and the live smoke test.

## Consequences

- A tutor can read all courses but cannot write another course, even though the
  other prefixes are visible.
- ATLAS can write only `atlas-atlas__*`; it can still read every tutor prefix
  for comparisons and syntheses.
- Spawned tutors keep their own MCP tools because no agent denies a prefix.
- The guard depends on `ctx.agentId` being populated for both direct and
  `sessions_spawn` runs. A gateway upgrade must re-verify the hook contract with
  a direct cross-scope probe and a spawned-tutor write; the delegation smoke
  covers reads, delegation, and scoped tool calls, not write denial.
- The gateway config, entrypoint, and plugin stay versioned and are mounted
  read-only; tokens are injected only at container start.
- Read isolation is not provided by this design. It is not required: the study
  service already excludes `personal` and `restricted` sources from every MCP
  result.

## Alternatives considered

- **Deny every other MCP prefix per agent:** rejected; the deny is inherited by
  spawned children and removes the tutor's own tools.
- **One global MCP configuration:** rejected; every agent would use one token
  and writes could not be attributed or scoped.
- **Per-session MCP overrides:** rejected; they require `operator.admin`, are
  not applied to dynamic sessions, and are not inherited by spawned children.
- **MCP identity header per agent:** rejected; the transport sends only static
  configured headers.
- **Accept the bundle leak without a guard:** rejected; an agent could borrow
  another scope's write tool and valid token, violating the write-only-own
  acceptance criterion.
- **Drop `sessions_spawn` and use a single agent:** rejected; the ticket
  requires six isolated tutors with separate prompts, models, and sessions.
