# ADR-0005: Per-scope MCP token isolation

- Status: Accepted; amended 2026-12-11 by ADR-0012 (gateway bundle merge and write guard), 2026-12-15 by ADR-0015 (ATLAS-only durable quiz progress write), and 2027-01-02 by ADR-0019 (single internal MCP token with path-scope enforcement)
- Date: 2026-12-05

## Context

Seven agents share one study service: ATLAS plus six course tutors. They all
need to read broadly, but a tutor must not write into another course, and a
prompt-injection or delegation mistake must not become cross-course corruption.
OpenClaw plugin APIs are experimental, so the agent boundary must stay stable
and narrow.

## Decision

Expose the study service as Streamable HTTP MCP at `/mcp/{scope}`. There are
seven scopes: `atlas`, `ada`, `euler`, `turing`, `codd`, `shannon`, and `berners`.

- Each scope has its own bearer token, stored hashed at rest.
- The server derives the allowed course from the token; the model never supplies
  or claims a scope.
- Reads are broadly allowed so tutors can consult other courses.
- Writes are limited: ATLAS may write cross-course `syntheses/` and durable
  quiz progress state through ATLAS-only `quiz_progress_save` (not wiki
  content); a tutor may write only its own course and cannot save quiz
  progress.
- Every tool has an explicit read/write scope in the MCP contract. Forbidden
  writes return a stable structured error.
- Each agent is configured with only its own MCP server prefix. OpenClaw merges
  workspace bundles, so ADR-0012 adds a gateway hook that blocks a write through
  another agent's prefix. Agents have no `exec`, shell, browser-control, or
  config tools. When a search provider is configured, external research goes
  through a read-only search/fetch tool and is marked `external`; this deployment
  leaves `web_search` and `web_fetch` denied because no provider is configured.
- `personal` and `restricted` content never appears in MCP results. An explicit
  attempt to read it returns `mcp.sensitivity_blocked`.
- MCP errors are stable structured JSON in the text content: validation,
  forbidden scope, not found, conflict, unsupported, sensitivity blocked, and
  internal error. `structuredContent` is omitted because MCP clients validate it
  against the tool's success output schema even when `isError` is true.

The contract is specified in the product spec and covered by contract tests:
tool listing, schemas, structured errors, and a token for one course that cannot
read or write another course's private data.

## Consequences

- A leaked tutor token cannot write outside its course.
- Token rotation is per scope and does not affect other agents.
- The MCP layer, not prompt wording, is the security boundary.
- A tool added later must declare its scopes and be tested through the same
  contract; there is no implicit "trusted agent" path.
- Token provisioning is part of setup and must be documented; the initial
  skeleton does not expose MCP yet, but the auth model is fixed now.

## Alternatives considered

- **One shared token with prompt-level rules:** rejected; prompts are not a
  security boundary.
- **Separate service per course:** rejected; six deployments and duplicate
  schemas for no isolation benefit at this scale.
- **Direct database access for agents:** rejected; bypasses policy, provenance,
  and audit.
