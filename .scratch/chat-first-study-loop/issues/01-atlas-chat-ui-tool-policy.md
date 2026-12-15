# 01: ATLAS chat UI tool policy

**What to build:** ATLAS can use structured questions, pinned widgets, and session task status in the Control UI while every tutor and host surface stays closed. The effective gateway policy and its contract tests prove that only ATLAS receives the chat-first UI tools.

**Blocked by:** None (can start immediately).

**Status:** done

- [x] ATLAS's effective deny list removes the whole UI tool group, `ask_user`, `progress_card`, and the `update_plan` compatibility alias.
- [x] ATLAS explicitly denies `browser`, `screen`, `dashboard`, `terminal`, `portal`, and the real `canvas` tool via `canvas*`, so removing the UI group does not expose non-widget UI surfaces; the bare `canvas` alias is not denied because OpenClaw expands it to `show_widget`.
- [x] Every tutor keeps the whole UI group, `ask_user`, and `progress_card` denied; no tutor receives `show_widget` or the structured question tool.
- [x] All agents keep shell, filesystem, gateway/config, web, memory, messaging, automation, and other host tools denied; `bundle-mcp` remains available.
- [x] Config contract tests lock the effective ATLAS and tutor deny lists, including that `update_plan` cannot indirectly re-deny `progress_card` and that `canvas*` denies canvas without re-denying `show_widget`.
- [x] README, operations, and glossary describe the ATLAS-only chat UI tools and the requirement to edit the gateway config and recreate the gateway.
- [x] The gateway config parses and the OpenClaw config contract suite passes.

## Comments

- `5fb60b8` feat(openclaw): enable ATLAS chat UI tools for chat-first study loop
- `4f89ba9` docs: restore remote Control UI chat phrase and glossary chat UI tools
- `c4da5cf` docs(tickets): close 01 atlas chat UI tool policy
- `0519e0b` fix(openclaw): deny canvas surfaces by glob so ATLAS keeps widgets

Verification:

- `.venv/bin/python -m pytest -q` — 453 passed.
- `.venv/bin/python -m pytest tests/test_openclaw_config.py -q` — 41 passed, including the effective ATLAS and tutor policy tests and the scope-guard runtime tests.
- Live policy check against the pinned gateway image `ghcr.io/openclaw/openclaw:2026.9.4`: read `docker/openclaw.json` and ran its `expandPolicyWithPluginGroups` and `createToolPolicyMatcher` code. ATLAS allows `show_widget`, `ask_user`, and `progress_card`, denies `canvas`, `browser`, `screen`, `dashboard`, `terminal`, and `portal`; every tutor denies `show_widget`, `canvas`, `ask_user`, and `progress_card`.
- `uv run ruff check src tests migrations scripts` — clean; `uv run ruff format --check src tests migrations scripts` — clean; `uv run mypy src` — clean.
- README, `docs/operations.md`, and `GLOSSARY.md` document the ATLAS-only chat UI tools, the tutor denials, and the read-only `docker/openclaw.json` edit/test/recreate-gateway workflow.

Code review (Standards + Spec):

- The Spec review found that OpenClaw 2026.9.4 expands the bare `canvas` policy name to `show_widget`, so the original explicit `canvas` deny inverted the policy: ATLAS lost widgets and kept canvas. `canvas*` now denies the real canvas tool without touching `show_widget`, and contract tests assert the expanded policy rather than only the raw deny list.
- Aligned the canonical term to **Chat-first UI tools** across README, operations, glossary, ADR, and spec.
- Recorded ADR-0015's amendment of ADR-0012 for the ATLAS-only `review_decide` write.
- Added rollout-status notes to README and operations so the broader chat-first docs are not read as already shipped while tickets 02-10 remain open.
