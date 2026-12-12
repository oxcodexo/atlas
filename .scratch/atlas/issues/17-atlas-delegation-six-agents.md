# 17: ATLAS delegation and six-agent topology

**What to build:** ATLAS receives a question, identifies the course, and delegates to the right tutor. All six tutors exist with separate workspaces, prompts, models, and tool policies; each can read across courses but write only its own, while ATLAS writes only syntheses.

**Blocked by:** 16 (OpenClaw and ADA tutor cited answer).

**Status:** done

- [x] ATLAS and the six tutors are configured with separate workspaces, system prompts, model assignments, tool policies, and sessions.
- [x] Each tutor is paired with its confirmed course title, and the pairing is visible in the agent configuration and audit.
- [x] ATLAS identifies the course and delegates with course, question, mode, context, and the resolved request language; the correct tutor answers.
- [x] ATLAS and every tutor mirror the latest user message language per reply and fall back to the account UI language through `user_profile` when the request is ambiguous.
- [x] Explain, solve, quiz, and review modes reach the appropriate tutor behavior.
- [x] Tutors can read all courses but write only their own; ATLAS writes only cross-course syntheses.
- [x] No agent has shell, config, or host-access tools.
- [x] A smoke test routes one question per course and the audit shows the delegation chain and tools used.

## Comments

Completed in `857438b` (ATLAS + six tutors, scoped MCP bundles, write
guard, and the six-course delegation smoke), `ed656ff` (review fixes:
strict MCP input validation, runtime scope-guard tests, and doc fixes),
and `608f0a6` (publish the reserved `reason` annotation, clarify the
mixed-language fallback, and correct the plugin note in the spec).

Verification:

- `uv run pytest -q`: 263 passed.
- `make lint`: ruff and frontend typecheck passed.
- `make typecheck`: mypy and frontend typecheck passed.
- `docker compose exec -T gateway node dist/index.js config validate`:
  valid. The only warning is the known disabled-heartbeat notice.
- `agents list`: `ada`, `atlas`, `berners`, `codd`, `euler`, `shannon`,
  `turing`.
- `plugins list`: `atlas-scope-guard` enabled.
- Scope-guard runtime tests (`node --test
  docker/openclaw/plugin-scope-guard/index.test.cjs`): 5 passed. Own
  writes are allowed, cross-scope writes are blocked for `wiki_apply`,
  `wiki_propose`, and `review_submit`, cross-course reads are allowed,
  and an unknown calling agent fails closed.
- Live scope probe: ATLAS was blocked from `atlas-ada__wiki_apply` and
  `atlas-codd__wiki_apply`; ADA was allowed `atlas-ada__wiki_apply` and
  blocked from `atlas-codd__wiki_apply`.
- Full six-course smoke (`uv run python
  scripts/smoke_atlas_delegation.py`): passed. It routed one question per
  course, checked a French or English answer with a working citation for
  every tutor, verified the `[ATLAS DELEGATION v1]` envelope
  (`course`, `question`, `mode`, `language`, `context`), verified EULER's
  `mode: solve` and the other five `explain`, checked the gateway
  delegation chain (6 ATLAS spawns, 2 delegated runs per tutor with at
  least one success), and checked the per-scope study audit tools (ADA 1,
  EULER 3, TURING 3, CODD 1, SHANNON 3, BERNERS 2 calls).
- MCP schema regression: every tool publishes `additionalProperties:
  false` plus the reserved `reason` annotation. `user_profile` accepts
  `reason` and rejects `bogus` with `mcp.validation_error`.

Coverage notes:

- The smoke uses one question per course as the ticket requires. Explain
  is live for five courses and solve for EULER. Quiz and review are
  implemented as tutor prompt contracts (a tutor-led quiz with withheld
  answers; a draft review against evidence); they are not separate live
  turns because the free provider tier is rate-limited.
- The ambiguous-language fallback is shared by all seven prompts and the
  `user_profile` MCP tool. It was live-verified for ADA in ticket 16 with
  a formula request; the six tutors use the same rule. The schema now
  also publishes the reserved `reason` annotation so the gateway does not
  reject the model's explanatory annotation before the tool is called.
- Cross-course reads use the scope-independent read tools. Write
  isolation is enforced by the scope guard and the token scope. The
  smoke's study audit is per tutor; the guard's read/write decisions are
  covered by the runtime test and the live probe above.
- External `web_search` and `web_fetch` remain denied because this
  deployment has no search provider. The prompts still require labelling
  any pre-existing external source and never inventing a URL. This is
  documented in ADR-0005 and `docs/operations.md`.
- The `atlas-scope-guard` plugin is an accepted deviation from the
  spec's preference for avoiding plugin APIs, recorded in ADR-0012.
