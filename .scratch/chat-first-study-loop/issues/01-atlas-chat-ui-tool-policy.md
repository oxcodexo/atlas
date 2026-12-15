# 01: ATLAS chat UI tool policy

**What to build:** ATLAS can use structured questions, pinned widgets, and session task status in the Control UI while every tutor and host surface stays closed. The effective gateway policy and its contract tests prove that only ATLAS receives the chat-first UI tools.

**Blocked by:** None (can start immediately).

**Status:** ready-for-agent

- [ ] ATLAS's effective deny list removes the whole UI tool group, `ask_user`, `progress_card`, and the `update_plan` compatibility alias.
- [ ] ATLAS explicitly denies `browser`, `screen`, `dashboard`, `terminal`, `portal`, and `canvas`, so removing the UI group does not expose non-widget UI surfaces.
- [ ] Every tutor keeps the whole UI group, `ask_user`, and `progress_card` denied; no tutor receives `show_widget` or the structured question tool.
- [ ] All agents keep shell, filesystem, gateway/config, web, memory, messaging, automation, and other host tools denied; `bundle-mcp` remains available.
- [ ] Config contract tests lock the effective ATLAS and tutor deny lists, including that `update_plan` cannot indirectly re-deny `progress_card`.
- [ ] README, operations, and glossary describe the ATLAS-only chat UI tools and the requirement to edit the gateway config and recreate the gateway.
- [ ] The gateway config parses and the OpenClaw config contract suite passes.
