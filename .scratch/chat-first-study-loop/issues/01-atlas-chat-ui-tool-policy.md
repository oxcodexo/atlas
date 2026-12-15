# 01: ATLAS chat UI tool policy

**What to build:** ATLAS can use structured questions, pinned widgets, and session task status in the Control UI while every tutor and host surface stays closed. The effective gateway policy and its contract tests prove that only ATLAS receives the chat-first UI tools.

**Blocked by:** None (can start immediately).

**Status:** done

- [x] ATLAS's effective deny list removes the whole UI tool group, `ask_user`, `progress_card`, and the `update_plan` compatibility alias.
- [x] ATLAS explicitly denies `browser`, `screen`, `dashboard`, `terminal`, `portal`, and `canvas`, so removing the UI group does not expose non-widget UI surfaces.
- [x] Every tutor keeps the whole UI group, `ask_user`, and `progress_card` denied; no tutor receives `show_widget` or the structured question tool.
- [x] All agents keep shell, filesystem, gateway/config, web, memory, messaging, automation, and other host tools denied; `bundle-mcp` remains available.
- [x] Config contract tests lock the effective ATLAS and tutor deny lists, including that `update_plan` cannot indirectly re-deny `progress_card`.
- [x] README, operations, and glossary describe the ATLAS-only chat UI tools and the requirement to edit the gateway config and recreate the gateway.
- [x] The gateway config parses and the OpenClaw config contract suite passes.

## Comments

- `5fb60b8` feat(openclaw): enable ATLAS chat UI tools for chat-first study loop
- `4f89ba9` docs: restore remote Control UI chat phrase and glossary chat UI tools

Verification:

- `.venv/bin/python -m pytest -q` — 446 passed.
- `.venv/bin/python -m pytest tests/test_openclaw_config.py -q` — 34 passed, including the ATLAS and tutor deny-list contract tests and the scope-guard runtime tests.
- Parsed `docker/openclaw.json` with the documented env substitutions and checked the effective policy: ATLAS denies `browser`, `screen`, `dashboard`, `terminal`, `portal`, and `canvas`, permits `ask_user`, `progress_card`, and `show_widget`, and does not deny `group:ui`, `update_plan`, or `bundle-mcp`; every tutor denies `group:ui`, `ask_user`, and `progress_card` while keeping `bundle-mcp` available.
- README, `docs/operations.md`, and `GLOSSARY.md` document the ATLAS-only chat UI tools, the tutor denials, and the read-only `docker/openclaw.json` edit/test/recreate-gateway workflow.
