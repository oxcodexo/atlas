# ADR-0013: Prefix-bound assessment reads at the gateway

- Status: Accepted; amended 2026-12-15 by ADR-0015 (ATLAS quiz and attempt read tools) and 2027-01-02 by ADR-0019 (single internal MCP token with path-scope enforcement)
- Date: 2026-12-12
- Amends: ADR-0012 (scoped MCP bundles and a gateway write guard)

## Context

ADR-0012 intentionally allowed cross-course reads because OpenClaw merges every
workspace bundle into every agent. That is safe for wiki and source material:
tutors need it for comparisons, and ATLAS needs it for syntheses. Assessment
data is different. Quizzes, attempts, mastery, progress, and review items are
private to one course, and the MCP scope table already says `quiz_get`,
`progress_get`, `mastery_get`, and `review_status` are own-scope (ATLAS reads
all progress and review items).

The study service enforces that scope from the token. Without a gateway check,
however, a tutor can call another course's prefix and borrow its bearer token,
so the service sees the other scope and returns the data. The write guard from
ADR-0012 does not cover reads.

## Decision

Extend the `atlas-scope-guard` `before_tool_call` hook:

- Write and execution tools (`wiki_apply`, `wiki_propose`, `review_submit`,
  `quiz_generate`, `quiz_grade`, `sandbox_run`) remain allowed only through the
  caller's own prefix.
- Assessment read tools (`quiz_get`, `progress_get`, `mastery_get`,
  `review_status`) are allowed only through the caller's own prefix. A missing
  `ctx.agentId` fails closed.
- Wiki and source reads (`wiki_index`, `wiki_search`, `wiki_get`,
  `source_search`, `source_get_page`, `wiki_lint`) and `user_profile` stay
  cross-course.
- ATLAS reads all progress, mastery, and review items through its own
  `atlas-atlas__*` prefix, using the `course` argument where it needs a single
  course.
- The study token remains the second boundary: if the hook is removed, a token
  still cannot write or read assessments outside its own scope.

## Consequences

- A tutor can no longer borrow another course's token to read assessments.
- The entrypoint, plugin, glossary, README, operations doc, and contract tests
  must stay in sync when assessment tools change.
- Cross-course wiki and source reads remain intentional; this decision does not
  add general read isolation.

## Alternatives considered

- **Leave all reads cross-course:** rejected; assessment data is private even
  though wiki content is broadly readable.
- **Hide other prefixes from each agent:** rejected; OpenClaw merges workspace
  bundles, as recorded in ADR-0012.
- **Deny other prefixes in agent tool policy:** rejected; the deny is inherited
  by spawned tutors and removes their own tools, as recorded in ADR-0012.
