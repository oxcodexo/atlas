# 26: Tailscale deployment

**What to build:** The student can reach the study app and OpenClaw Control UI from another device on the tailnet without opening a public port. Local loopback behavior remains the default.

**Blocked by:** 16 (OpenClaw and ADA tutor cited answer), 25 (Backups, restore, audit, usage).

**Status:** done

- [x] Tailscale Serve exposes the study app and Control UI on the tailnet only; no public ports are opened.
- [x] Secure cookies and trusted proxy headers are configured so login works through the tailnet hostname.
- [x] A remote verification checklist covers login, source viewing, wiki, quiz, and Control UI chat.
- [x] The local `127.0.0.1` workflow still works unchanged.
- [x] Deployment notes explain how to enable, disable, and audit remote access.

## Comments

Implemented in `cf80a06` (`Add opt-in Tailscale Serve remote access`).

- `scripts/tailscale-serve.sh enable|disable|status` owns only the two ATLAS
  Serve routes (study on HTTPS 443, Control UI on 8443), never Funnel, and
  refuses to expose non-loopback Docker port mappings.
- `ATLAS_COOKIE_SECURE=auto` marks the session and CSRF cookies Secure only on
  HTTPS requests; Uvicorn trusts forwarded headers from the loopback-published
  port, and `ATLAS_PUBLIC_BASE_URL` plus the gateway Control UI origin follow
  the tailnet hostname.
- The default Compose stack still publishes only `127.0.0.1:8000`,
  `127.0.0.1:18789`, and `127.0.0.1:20128`.
- `docs/operations.md` and `README.md` document enable, disable, audit, and the
  remote verification checklist.

Verification: `uv run pytest` (413 passed), `uv run ruff check src tests
scripts`, `uv run ruff format --check src tests scripts`, `uv run mypy src`,
`npm --prefix frontend run typecheck`, `npm --prefix frontend run build`, and
`docker compose config --quiet` all pass. Live Tailscale Serve verification was
not run because the Tailscale CLI is not installed in this environment; the
script's shell syntax and its contracts are covered by
`tests/test_tailscale_deploy.py`.
