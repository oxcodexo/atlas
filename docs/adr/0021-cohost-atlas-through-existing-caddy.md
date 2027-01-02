# ADR-0021: Co-host Atlas sites on an existing Caddy edge

- Status: Accepted
- Date: 2027-01-02
- Amends: ADR-0018 (public VPS ingress with DuckDNS and Caddy)

## Context

The standalone Atlas deployment gives its opt-in `caddy` service host TCP
80/443. Some VPS hosts already run another Caddy container that owns those
ports and serves many unrelated domains, such as a separate `central-caddy`
from another Compose project. Stopping that container to start Atlas's edge
would take those other sites offline, and moving their domains into the Atlas
edge would duplicate their configuration and certificates.

Atlas's Caddy configuration is already scoped to six exact hostnames under
`ATLAS_DUCKDNS_BASE` plus shared security/proxy snippets and HTTP-to-HTTPS
redirects. The only parts that conflict with another Caddy edge are the
global options block and the catch-all 404 site blocks.

## Decision

Split the Caddy configuration into two files:

- `docker/caddy/Caddyfile` keeps the global options (`admin off`, file-system
  storage at `/data`), `import /etc/caddy/sites.caddy`, and the `http://` and
  `https://` catch-all 404 blocks. It remains the config for the standalone
  `caddy` service, which mounts both files read-only.
- `docker/caddy/sites.caddy` contains only the reusable snippets
  (`security_headers`, `frame_deny`, `strip_forwarded_headers`,
  `proxy_headers`), the six exact Atlas site blocks (`study`, `mcp`, `auth`,
  `ctrl`, `sandbox`, `9router`), and their six explicit `http://<host>`
  redirects. It has no global options block and no catch-all sites, so it can
  be imported into another Caddyfile that already has its own global block and
  other domains.

Support an opt-in co-hosted deployment mode on hosts where an existing Caddy
already owns ports 80/443:

- Build the Atlas Caddy image (`atlas-caddy:0.1.0`) first with
  `docker compose build caddy`, then run the existing central Caddy container
  from that same image. Stock `caddy:2.8-alpine` lacks the pinned
  `caddy-ratelimit` module that the Atlas site blocks use.
- Attach the central Caddy container to the external `atlas_edge` network so
  the imported blocks can resolve the `study`, `gateway`, and `router`
  upstreams over the shared Compose network.
- Set `ATLAS_DUCKDNS_BASE` on the central Caddy container so the imported
  site addresses and upstream routes expand to the same public hostnames.
- Bind-mount Atlas's `docker/caddy/sites.caddy` read-only into the central
  container and add a top-level `import /etc/caddy/sites.caddy` directive to
  the existing central Caddyfile. Keep the central Caddyfile's own global
  options, existing site blocks, and certificates.
- Do not start the Atlas `caddy` service (or run `make caddy-up`) in this mode.
  The Atlas application services still start normally and publish only their
  loopback ports.
- Never copy Atlas's `http://` or `https://` catch-all blocks into a shared
  Caddyfile: they would intercept requests for every other domain served by
  that edge.

The central Caddy retains its existing ACME account and certificate storage;
the imported exact-host blocks participate in its normal automatic HTTPS and
HTTP-01 handling. All Atlas path allowlists, blocked paths, rate limits,
security headers, forwarded-header handling, and redirects remain in force
because the same site blocks are imported unchanged.

## Consequences

- A shared host can serve Atlas on the same six DuckDNS hostnames without
  stopping or reconfiguring the other projects' Caddy domains.
- Standalone Atlas deployments keep the existing behavior: the `caddy`
  service mounts both files, owns ports 80/443, and returns 404 for unknown
  hosts.
- The central Caddy is now part of Atlas's public edge for those exact hosts:
  updating `sites.caddy`, recreating the central container, or upgrading its
  image must be coordinated, and the central container must keep access to
  `atlas_edge` and the Atlas bind mount.
- Contract tests must keep `sites.caddy` import-safe (no global options or
  catch-alls), verify the standalone `Caddyfile` import and catch-alls, and
  pin both mounts in Compose.

## Alternatives considered

- **Stop the existing central Caddy and start Atlas's caddy:** rejected because
  it would break unrelated sites on the same VPS.
- **Copy the Atlas site blocks into the central Caddyfile:** rejected because
  the duplicated configuration would drift from Atlas, tests, and docs, and
  changes would require editing the other project manually.
- **Run the central Caddy with stock `caddy:2.8-alpine`:** rejected because it
  lacks the `rate_limit` handler used by Atlas login, OAuth, Control UI, and
  9Router site blocks; the existing container must use the built
  `atlas-caddy:0.1.0` image.
- **Attach Atlas's caddy to an alternative internal port:** rejected because it
  adds a second TLS edge, certificate lifecycle, and proxy hop without solving
  the port ownership conflict cleanly.
