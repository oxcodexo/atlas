# ADR-0020: Public 9Router dashboard host with blocked model API paths

- Status: Accepted
- Date: 2027-01-02
- Amends: ADR-0004 (9Router as the sole model gateway; dashboard loopback-only rule), ADR-0018 (public VPS ingress; 9Router has no Caddy hostname rule)

## Context

ADR-0004 and ADR-0018 kept 9Router loopback-only because it stores provider
credentials and is the internal model gateway. Reaching its dashboard only
through an SSH tunnel is cumbersome on a VPS: the owner needs a browser-based
way to log in, configure providers and models, create combos, and issue the API
key consumed by Study, worker, and OpenClaw as `ATLAS_ROUTER_API_KEY`.

The dashboard is a Next.js application with its own password/JWT login and
management APIs under `/api/*`. The model-facing OpenAI-compatible endpoints
are exposed by the same process at `/v1/*`, `/v1beta/*`, `/api/v1/*`,
`/api/v1beta/*`, `/responses`, `/codex/*`, and `/systemone`. Making the
dashboard reachable must not make those public model inference paths available
or change the internal Compose endpoint `http://router:20128/v1`.

## Decision

Add one explicit public Caddy site address under the existing DuckDNS base:

- `https://9router.<ATLAS_DUCKDNS_BASE>` (`9router.<base>`) proxies
  `router:20128` over the `edge` network. `9router` is a valid DNS label even
  though it starts with a digit, and Caddy accepts it as an exact site
  address. The HTTP site redirects to HTTPS, receives its own exact Let's
  Encrypt HTTP-01 certificate, and participates in the same `http://` and
  `https://` catch-all 404s for unknown hosts.
- The `9router.<base>` block imports the shared security headers, frame denial,
  forwarded-header stripping, and proxy header mapping. It sets
  `X-Forwarded-Proto: https`, so 9Router's login cookie logic marks its auth
  cookie `Secure` even while the container keeps `AUTH_COOKIE_SECURE=false`
  for loopback development.
- Before proxying, Caddy matches the model-facing paths and returns `404`:
  `/v1`, `/v1/*`, `/v1beta`, `/v1beta/*`, `/api/v1`, `/api/v1/*`,
  `/api/v1beta`, `/api/v1beta/*`, `/responses`, `/responses/*`, `/codex`,
  `/codex/*`, `/systemone`, and `/systemone/*`.
- All remaining paths on the exact `9router.<base>` host are proxied to
  `router:20128`: the dashboard pages, Next.js static assets, `/api/auth/*`
  login/logout/status, `/api/keys*`, `/api/combos*`, `/api/providers*`,
  `/api/models*`, `/api/settings*`, `/api/usage/*`, `/api/health`, `/api/init`,
  and the other authenticated management endpoints needed by the dashboard.
  `/api/health` and the bootstrap `/api/init` ping are unauthenticated; the
  management APIs require 9Router's session cookie.
- Caddy rate-limits `/api/auth/login` to 10 requests per minute per remote host
  and the rest of the dashboard/management surface to 300 requests per minute
  per remote host. The edge limit uses the real client address; 9Router's
  internal limiter sees the Caddy bridge peer.
- Compose keeps the loopback publication `127.0.0.1:20128:20128` and the
  container network URL `http://router:20128/v1`. Study, worker, and OpenClaw
  continue to call that internal Compose URL with `ATLAS_ROUTER_API_KEY`; no
  public router URL is configured as `ATLAS_ROUTER_URL`. The Caddy edge gains
  an explicit `router` dependency so the site block can start with the stack.

This decision supersedes only the statements in ADR-0004 that the dashboard is
loopback-only/no public hostname and in ADR-0018 that 9Router never gets a
Caddy hostname and is reachable only through an SSH tunnel. It preserves the
rest of ADR-0004: 9Router remains the sole model/embedding gateway, provider
credentials stay in 9Router, there is no second router or fallback endpoint,
and the OpenAI-compatible model API stays container-internal and loopback-only.
It also preserves ADR-0018's exact-host allowlists, security headers, rate
limits, certificate model, and catch-all 404s.

## Consequences

- The VPS needs the `9router` label to resolve to the same IPv4 address and
  Caddy obtains one more exact certificate; firewall ports remain TCP 80/443
  only, and the application ports including `20128` stay loopback-only.
- The owner can open `https://9router.<base>`, log in with
  `ROUTER_INITIAL_PASSWORD`, configure providers/models/combos, and create the
  9Router API key without an SSH tunnel. After changing it, recreate `study`,
  `worker`, and `gateway` so all clients use the new `ATLAS_ROUTER_API_KEY`.
- The public dashboard and management APIs are internet-facing behind
  9Router's own authentication plus the Caddy edge rate limit. Operators must
  keep `.env` mode `600` and out of Git, keep the generated
  `ROUTER_INITIAL_PASSWORD` and `ROUTER_JWT_SECRET` secret, use a strong unique
  password, rotate `ROUTER_JWT_SECRET` and recreate `router` if it leaks, and
  leave the hostname unshared if remote administration is not needed.
- Model inference requests to `https://9router.<base>/v1/*`,
  `/api/v1/*`, and the other denied paths return edge 404s; internal Compose
  traffic is unaffected.
- Contract tests and operator docs must cover the sixth exact host, the blocked
  path matcher, the edge rate limits, the unchanged loopback port, and the
  dashboard setup/API-key recreation procedure. Disabling public dashboard
  access later means removing the site block and recreating Caddy.

## Alternatives considered

- **SSH tunnel only (previous decisions):** rejected for this deployment because
  the owner needs browser access to configure providers and create the API key
  without maintaining a tunnel; loopback publication remains as a fallback.
- **Expose the full 9Router host including `/v1/*`:** rejected because it would
  publicly expose model inference and API-key-authenticated model access using
  provider credentials that are meant to stay inside the Docker edge network.
- **Allowlist only selected dashboard management paths:** rejected because the
  Next.js dashboard and its management APIs evolve and need static assets,
  auth, and assorted `/api/*` endpoints; a denylist of all model-facing paths
  keeps the dashboard working while still returning 404 for inference paths.
- **Move 9Router to a separate hostname outside the DuckDNS base or open a new
  firewall port:** rejected; the exact `9router.<base>` label fits the existing
  Caddy/DuckDNS/HTTP-01 model with no extra port.
