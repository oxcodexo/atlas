# 03: VPS public ingress with DuckDNS and Caddy, Tailscale removed

**What to build:** The stack deploys on a VPS with a free DuckDNS base name and a Caddy edge proxy in Compose. Exact public hostnames under the DuckDNS base serve the Study app, MCP endpoint, OAuth authorization server, Control UI, and widget sandbox over Let's Encrypt HTTPS, while every other path/host, internal owner MCP endpoints, API docs, and 9Router remain unreachable from the public edge. Tailscale Serve is removed and deployment docs/ADRs describe the new topology.

**Blocked by:** 01 (Generic public-origin configuration and Control UI links)

**Status:** done

- [x] Compose adds a Caddy edge service on the shared edge network publishing host ports 80/443, with persistent certificate config/data storage and automatic per-host Let's Encrypt HTTP-01 certificates for `study`, `mcp`, `auth`, `ctrl`, and `sandbox` under the configured DuckDNS base.
- [x] Public routing uses exact host and path allowlists: Study UI/API and the `/connect` path on `study.<base>`, `/mcp` and protected-resource metadata on `mcp.<base>`, OAuth endpoints and metadata on `auth.<base>`, OpenClaw Control UI with WebSocket support on `ctrl.<base>`, and widget sandbox on `sandbox.<base>`; all other hosts and paths return 404 at the edge.
- [x] The Study host blocks `/mcp` and `/mcp/{scope}` at the proxy and disables interactive API docs and OpenAPI publicly; internal per-scope MCP endpoints remain reachable only inside the Docker network; 9Router has no public hostname and stays loopback-only.
- [x] Caddy preserves the public host and scheme, sets trusted forwarded-proto and sanitized client-IP headers with trusted proxy configuration for the Study app, and adds HSTS/security headers plus edge rate limits on public login/Control UI paths so HTTPS Secure cookies, origin checks, citations, and real-IP login lockouts work.
- [x] Public Study app login works over HTTPS with the existing owner password, Argon2id hashing, login rate limiting, and CSRF controls; Control UI enforces its gateway token and accepts the configured public Control UI origin; widget sandbox keeps its distinct unauthenticated origin and embedding behavior; allowed origins and WebApp URLs come from configured public origins.
- [x] All Tailscale Serve scripts, Tailscale-named env vars/compose wiring, hardcoded port-8443 frontend logic, tests, and docs are removed; deployment docs cover DuckDNS record setup, VPS firewall TCP 80/443, starting Caddy, setting public origins, SSH-tunnel access to loopback UIs (including 9Router), and changing hostnames later; a new ADR records the VPS public topology and supersedes local-first/tailnet-only exposure assumptions while keeping 9Router loopback-only.
- [x] Deployment config contract tests verify Compose/Caddy hosts, path allowlists, proxy headers, origins, certificate storage, and loopback-only services; existing Study app, Control UI, and widget tests pass with configured public origins.

## Comments

- Implementation commit: `52aaab9` (Add public VPS ingress with DuckDNS and Caddy); ticket-branch integration merge: `cba80d6`; health migration assertion fix after merging ticket 02: `6637e86`.
- Merge commit onto `feat/friend-readonly-mcp`: `bb1f004`.
- Verification on merged integration tree:
  - pytest full suite on ticket branch after merging integration and fixing the health migration assertion — 655 passed, 10 warnings.
  - targeted merged-tree suite (`test_deployment_contracts.py`, `test_health.py`, `test_config.py`, `test_security.py`, `test_openclaw_config.py`, `test_friend_keys.py`, `test_friend_keys_cli.py`, `test_migrations.py`) — 164 passed, 1 warning.
  - ruff check and ruff format --check — passed.
  - mypy — no issues found in 61 source files.
  - frontend: `npm run typecheck` and `npm run build` (locale check, tsc, vite build) — passed.
  - Compose config parse for `compose.yaml` and `compose.dev.yaml` — passed.
  - `sh -n docker/openclaw/gateway-entrypoint.sh` and Caddy `adapt` with `ATLAS_DUCKDNS_BASE=atlas-demo.duckdns.org` — passed.
  - legacy deployment-name scan outside ticket metadata — zero matches.
