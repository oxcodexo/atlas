# 26: Tailscale deployment

**What to build:** The student can reach the study app and OpenClaw Control UI from another device on the tailnet without opening a public port. Local loopback behavior remains the default.

**Blocked by:** 16 (OpenClaw and ADA tutor cited answer), 25 (Backups, restore, audit, usage).

**Status:** ready-for-agent

- [ ] Tailscale Serve exposes the study app and Control UI on the tailnet only; no public ports are opened.
- [ ] Secure cookies and trusted proxy headers are configured so login works through the tailnet hostname.
- [ ] A remote verification checklist covers login, source viewing, wiki, quiz, and Control UI chat.
- [ ] The local `127.0.0.1` workflow still works unchanged.
- [ ] Deployment notes explain how to enable, disable, and audit remote access.
