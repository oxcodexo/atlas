# ADR-0018: Public VPS ingress with DuckDNS and Caddy

- Status: Accepted; amended 2027-01-02 by ADR-0020 (adds exact `https://9router.<base>` dashboard host with public model API paths returning 404; operator docs and tests updated) and ADR-0021 (splits the import-safe `sites.caddy` so an existing central Caddy can co-host the exact Atlas site blocks without starting the Atlas caddy container)
- Date: 2026-12-27
- Amends: ADR-0001 (local-first Compose topology), ADR-0004 (9Router stays loopback-only), ADR-0015 (Control UI origin resolution), ADR-0016 (dedicated widget sandbox origin)

## Context

ATLAS is local-first, but friend sharing requires stable public HTTPS
hostnames that hosted MCP clients and browsers can reach. Those clients need
OAuth discovery and authorization endpoints on a trusted certificate, while the
owner must keep the Study app login, write-capable MCP endpoints, internal
tooling, and 9Router off the public internet. ADR-0001 deliberately published
only loopback ports and left remote access to a private overlay; ADR-0016 added
a second remote origin for pinned widget iframes. That private-overlay
mechanism is removed in favor of a VPS-oriented public edge with exact
host/path allowlists.

## Decision

Use one DuckDNS base name whose IPv4 A record points at the VPS, plus an
opt-in Caddy edge service in Compose:

- `ATLAS_DUCKDNS_BASE` holds a bare base hostname such as
  `atlas-demo.duckdns.org`. The exact public names are `study.<base>`,
  `mcp.<base>`, `auth.<base>`, `ctrl.<base>`, and `sandbox.<base>`.
- The `caddy` service builds from `docker/caddy/Dockerfile` with Caddy v2.11.9
  and the `caddy-ratelimit` handler, joins only the `edge` network, publishes
  host TCP 80 and TCP 443, mounts `docker/caddy/Caddyfile` read-only, and
  persists certificates and configuration in the `caddy-data` and
  `caddy-config` volumes.
- Caddy obtains automatic per-host Let's Encrypt certificates through the
  HTTP-01 challenge. The admin API is disabled and certificate storage is
  `/data`; no wildcard certificate is used. Explicit `http://` and `https://`
  catch-all site blocks return 404 for every other host.
- Public routing is an exact host and path allowlist:
  - `study.<base>` serves the Study SPA and `/api/*` owner auth, `/login`,
    `/connect`, `/assets/*`, `/health`, and existing client routes. The edge
    blocks `/mcp`, `/mcp/*`, `/docs`, `/docs/*`, `/redoc`, `/redoc/*`, and
    `/openapi.json`; the Study service also disables interactive docs and the
    OpenAPI schema by default. Internal owner endpoints such as `/mcp/ada`
    remain reachable only inside the Docker network.
  - `mcp.<base>` serves only exact `/mcp`,
    `/.well-known/oauth-protected-resource/mcp`, and
    `/.well-known/oauth-protected-resource`.
  - `auth.<base>` serves only
    `/.well-known/oauth-authorization-server`,
    `/.well-known/openid-configuration`, `/authorize`, `/consent`, `/token`,
    and `/register`.
  - `ctrl.<base>` proxies `gateway:18789` including WebSocket upgrades.
  - `sandbox.<base>` proxies only `gateway:18790` for the widget sandbox; it
    keeps the distinct sandbox origin and omits frame-blocking headers and
    content-security policies that would break widget iframes.
- 9Router never gets a Caddy hostname. It remains loopback-only at
  `127.0.0.1:20128` per ADR-0004 and is reached only through an SSH tunnel for
  administration, along with the other loopback UIs.
- Caddy strips spoofed forwarding headers, preserves the public `Host`, sets
  `X-Forwarded-Proto: https` and `X-Real-IP`, and lets its reverse proxy add a
  sanitized `X-Forwarded-For` for the immediate peer. The Study app trusts
  forwarded headers only from loopback and private Docker networks through
  `FORWARDED_ALLOW_IPS`. HTTPS sessions get `Secure` cookies with
  `ATLAS_COOKIE_SECURE=auto`.
- The edge sends `Strict-Transport-Security` (`max-age=31536000;
  includeSubDomains`), `X-Content-Type-Options: nosniff`, `Referrer-Policy`,
  `Permissions-Policy`, and removes the `Server` header. Study, MCP, auth, and
  Control UI responses deny framing; the sandbox listener does not.
- Caddy applies per-client rate limits to public Study login, OAuth/auth
  routes, and the Control UI. The Study service keeps its database-backed login
  lockout and MCP/API protections.
- `ATLAS_PUBLIC_BASE_URL`, `ATLAS_CONTROL_UI_ORIGIN`, and
  `ATLAS_SANDBOX_ORIGIN` derive as `https://study.<base>`,
  `https://ctrl.<base>`, and `https://sandbox.<base>` from
  `ATLAS_DUCKDNS_BASE` when blank; explicit exact-origin overrides remain
  validated. The gateway entrypoint exports the same derived values so
  `controlUi.allowedOrigins` and `mcp.apps.sandboxOrigin` use generic public
  origins without hardcoded secondary ports.

This decision replaces the earlier loopback-only remote-access assumption in
ADR-0001 and updates the widget sandbox origin decision in ADR-0016. The
default stack still publishes only loopback application ports unless the
operator starts `caddy`, and ADR-0018 preserves ADR-0004's rule that 9Router is
never public.

## Consequences

- A VPS deployment needs DuckDNS resolution, TCP 80 for HTTP-01 and redirects,
  and TCP 443 for HTTPS; the firewall must not open application loopback ports.
- DNS or firewall mistakes fail certificate issuance visibly in Caddy logs;
  certificates and account state survive restarts in `caddy-data`.
- Changing hostnames requires updating the DuckDNS base, recreating Study,
  worker, gateway, and Caddy, and obtaining new exact certificates. Old names
  no longer match a Caddy site block and return 404.
- Public login, OAuth consent/token paths, and the Control UI are protected by
  edge rate limits plus their own authentication; MCP and owner endpoints keep
  their existing service-level authorization and rate limits.
- Security headers, caddy last-resort 404s, and Caddyfile/Compose contract tests
  must stay aligned with the allowlists and public route documentation.
- Operators must keep the DuckDNS update token out of the repository, use the
  documented SSH tunnels for loopback UIs and 9Router, and keep API docs
  disabled in public deployments.

## Alternatives considered

- **Private overlay remote access:** rejected because hosted MCP clients and
  OAuth discovery require public HTTPS endpoints with standard certificates.
- **Wildcard DuckDNS certificate:** rejected; per-host Let's Encrypt HTTP-01
  certificates for the five exact names avoid wildcard DNS validation and keep
  the edge allowlist explicit.
- **Publishing 9Router or a generic reverse proxy route:** rejected; 9Router is
  an internal model gateway with provider credentials and stays loopback-only
  as required by ADR-0004.
- **Exposing interactive API docs publicly:** rejected; `/docs`, `/redoc`, and
  `/openapi.json` stay disabled by default and are blocked on `study.<base>`.
- **Framing denial on the widget sandbox:** rejected; the sandbox origin must
  remain embeddable by the Control UI, so only the non-sandbox hosts deny
  framing.

## Amendments

- 2027-01-02: ADR-0020 adds an exact `https://9router.<base>` Caddy host for the
  9Router dashboard and management APIs while returning 404 for all public
  model API paths (`/v1*`, `/v1beta*`, `/api/v1*`, `/api/v1beta*`, `/responses`,
  `/codex*`, `/systemone`). The earlier statements above that 9Router never
  gets a Caddy hostname and is reached only through an SSH tunnel are
  superseded for that dashboard host only. 9Router remains loopback-bound at
  `127.0.0.1:20128` on the host, and Study/worker/OpenClaw keep using the
  Compose-only `http://router:20128/v1` API. The exact-host count is now six.
- 2027-01-02: ADR-0021 splits `docker/caddy/Caddyfile` into the standalone
  file (global options, import, catch-all 404s) and import-safe
  `docker/caddy/sites.caddy` (snippets, six exact sites, HTTP redirects) so a
  host whose existing central Caddy already owns ports 80/443 can run the
  Atlas image and import `sites.caddy` without starting the Atlas `caddy`
  service or affecting other domains.
