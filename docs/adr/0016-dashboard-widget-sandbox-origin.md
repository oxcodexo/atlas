# ADR-0016: Dedicated widget sandbox origin for pinned dashboard widgets

- Status: Accepted
- Date: 2026-12-19
- Amends: ADR-0001 (gateway loopback publication), ADR-0015 (MCP Apps and custom plugin UI remain rejected; built-in widget sandbox origin only)

## Context

OpenClaw 2026.9.4 renders pinned Control UI dashboard widgets, including the
ATLAS mastery overview from `show_widget`, in a sandboxed iframe served by a
dedicated sandbox listener on Gateway port + 1. The listener starts when
`board.get` includes widgets, and the browser must reach it directly on an
origin distinct from both the Control UI origin and the Gateway origin. Compose
previously published only `127.0.0.1:18789`, and no `mcp.apps.sandboxOrigin`
was configured, so both loopback and tailnet browsers retried and failed with
"Widget authorization failed after repeated refresh attempts."

## Decision

- Publish `127.0.0.1:18790:18790` for `gateway` in Compose alongside
  `127.0.0.1:18789`. Both remain loopback-only.
- Set `mcp.apps.sandboxOrigin` to `${ATLAS_TAILSCALE_SANDBOX_ORIGIN}` in
  `docker/openclaw.json`. The local default is `http://127.0.0.1:18790`;
  Tailscale Serve uses `https://<host>.<tailnet>.ts.net:9443`.
- Do not set `mcp.apps.enabled`. The built-in `show_widget` board path starts
  the sandbox listener through `board.get` without opting into the MCP Apps
  bridge or custom Control UI plugin UI; ADR-0015's rejection of those surfaces
  still stands.
- Extend `scripts/tailscale-serve.sh` to own a third Serve HTTPS route
  (`9443` to `http://127.0.0.1:18790`) in enable, disable, status, and loopback
  publication audits.

## Consequences

- Local and tailnet dashboard widgets load from a dedicated sandbox origin
  distinct from the Control UI, satisfying OpenClaw's origin validation.
- The gateway publishes two loopback ports (`18789` Control UI, `18790` widget
  sandbox). No public port is opened, and the sandbox listener serves only the
  isolated widget proxy and public renderer assets, never Control UI routes or
  user data.
- Deployments must recreate `gateway` after pulling these Compose or config
  changes.
