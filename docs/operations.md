# ATLAS operations

How to start, inspect, test, and troubleshoot the Phase 0 local stack. Product
behavior is specified in `.scratch/atlas/spec.md`; architecture decisions are in
`docs/adr/`.

**Rollout status:** The chat-first study loop and the library management
redesign are implemented: the study app uses the Tailwind CSS v4 + Radix design
system with a sidebar shell, light/dark/system themes, the complete source
Trash/Restore/permanent-delete and metadata-edit lifecycle, wiki page deletion
and course-move redirects, and the redesigned Sources, Wiki, System, Approvals,
and Settings pages. The accepted target state is tracked in
[`.scratch/chat-first-study-loop/spec.md`](../.scratch/chat-first-study-loop/spec.md)
and
[`.scratch/library-management-redesign/spec.md`](../.scratch/library-management-redesign/spec.md).

## Prerequisites

- Docker Engine or Docker Desktop with Compose v2
- `uv` (Python 3.13 is selected by `.python-version`)
- Node.js 22+ and npm (frontend build and Playwright)
- `openssl` (secret generation)
- A running Docker daemon for pytest and the browser smoke test, because both
  use PostgreSQL testcontainers

## First start

```bash
./scripts/init-secrets.sh
docker compose up --build -d
docker compose ps
```

`init-secrets.sh` copies `.env.example` to `.env` when needed, appends any
variables added to `.env.example` since an existing `.env` was created without
overwriting its current values, and generates random values for:

- `OPENCLAW_GATEWAY_TOKEN`, `ROUTER_INITIAL_PASSWORD`, and `ROUTER_JWT_SECRET`
  in `.env`
- `secrets/db_password.txt`
- `secrets/secret_key.txt`
- `secrets/admin_password.txt`

The initial local account is `student`. Its password is the content of
`secrets/admin_password.txt`:

```bash
cat secrets/admin_password.txt
```

Open <http://127.0.0.1:8000> and log in; the study app lands on **Wiki**, the
library home. Use **Open ATLAS** to open the stable ATLAS "Study" session in the
Control UI (`http://127.0.0.1:18789/chat/atlas`); the Control UI asks for
`OPENCLAW_GATEWAY_TOKEN`. The Control UI is the learning home for quizzes,
progress, and approvals, while the study app keeps **Sources**, **Wiki**,
**System**, and **Settings** with a separate login. Open **System** in the study
app to see API, database, worker, gateway, and router as `ok` with a timestamp,
run the model doctor, and reach **Approvals**; when backups are configured, a
backup card reports the latest run and size. The interface starts in English.
Operators who prefer French can switch under **Settings → Language**; the choice
is stored on the account and survives reload and new sessions. Source text,
Markdown, citations, filenames, and user-entered titles are never translated.
**Settings → Ingestion** edits the three runtime ingestion options described
below. The study app shell uses a left sidebar for Sources, Wiki, System, and
Settings that collapses into a mobile drawer on narrow screens, with a compact
top bar for page context, **Open ATLAS**, the theme menu, and the account menu.
The light/dark/system theme follows the operating system by default and
persists the chosen mode per browser, applying it before first paint.

To change the password after first login:

```bash
docker compose run --rm study atlas user-set-password
```

The one-shot `migrate` service runs `alembic upgrade head` before `study` and
`worker` start. `docker compose up` reruns it safely; Alembic skips revisions
already applied. To apply migrations alone:

```bash
docker compose run --rm migrate
```

### Migrations and a fresh volume

The migration chain creates the `vector` extension, auth tables, jobs, a worker
heartbeat table, the model doctor run and pinned configuration tables, and the
sources and source-pages tables. Applying it twice is a no-op. To verify from
scratch:

```bash
docker compose down -v
docker compose up --build -d
docker compose run --rm migrate
docker compose run --rm migrate
```

The second `migrate` invocation must succeed without applying a revision. The
pytest suite also runs the real Alembic chain against a fresh testcontainer
database.

### Code changes without rebuilding

The runtime image is large (Docling and PyTorch). For day-to-day changes, use
the development overlay instead of rebuilding it. Run
`cd frontend && npm ci` once on a fresh checkout:

```bash
make dev
```

`compose.dev.yaml` bind-mounts `src/` at `/app/src` with `PYTHONPATH=/app/src`,
runs uvicorn with `--reload`, mounts `frontend/dist/` at `/app/static`, and
mounts `migrations/` plus `alembic.ini` into the migrate service. Backend edits
reload the API; frontend changes need only:

```bash
npm --prefix frontend run build
```

Refresh the browser afterwards, or run `npm --prefix frontend run dev` on port
5173 for HMR. Apply new migrations with `make dev-migrate`, and restart the
worker after worker code changes:

```bash
docker compose -f compose.yaml -f compose.dev.yaml restart worker
```

`make dev` also rebuilds the small `sandbox` image. Changes under `exercises/`
or `docker/sandbox/` require that rebuild, then
`docker compose up -d sandbox` to recreate the runner.

Rebuild the study image with `make up` after changing Python dependencies, the
study Dockerfile, or other image contents. The Dockerfile installs dependencies
before copying `src/`, so later source-only rebuilds reuse the dependency layer.
Only `study` declares the build for the shared `atlas-study:0.1.0` image;
`migrate` and `worker` reuse it, so one image build updates all three services.

### Building images on a disk-constrained VPS

Compose `up --build` expands to the selected service and its `depends_on`
closure. Before this workflow was tightened, `docker compose up -d --build
caddy` pulled in `study`, `gateway`, and `router`, and `study` in turn pulled in
`migrate`, `gateway`, `router`, and `sandbox`; every selected buildable service
was rebuilt, and the shared study Dockerfile was scheduled for `migrate`,
`study`, and `worker`. Caddy now deliberately has no `depends_on` (it returns
502 until its upstreams are running), and only `study` builds the shared image.

Start the full stack first, building the large runtime image and the small
sandbox sequentially:

```bash
./scripts/init-secrets.sh
docker compose build study
docker compose build sandbox
docker compose up -d --no-build
```

`make up` does the same sequence, and `make build-study`,
`make build-sandbox`, and `make build-caddy` build one image at a time. Do not
use `docker compose up --build -d` as a routine rebuild on a disk-constrained
host; it asks Compose to build every selected buildable service before starting.

Build and start the opt-in public edge separately after the stack is running:

```bash
docker compose build caddy
docker compose up -d --no-build caddy
```

`make caddy-up` wraps those two commands. Avoid the stacked shortcut
`docker compose up -d --build caddy` as a habit: build the edge explicitly and
start it with `--no-build` so a build never implicitly starts or recreates
application services. Once its image exists, `docker compose up -d caddy` also
starts only Caddy, because it has no Compose dependencies.

The Caddy image downloads Caddy's official prebuilt Caddy 2.11.9 custom binary
with the pinned `github.com/mholt/caddy-ratelimit@v0.1.0` plugin from the
`caddyserver.com` download API instead of compiling Caddy and its Go modules on
the VPS. `docker/caddy/Dockerfile` pins the SHA-256 for `linux/amd64`,
`linux/arm64`, and `linux/arm/v7`, verifies the checksum, confirms the binary is
`v2.11.9`, and checks `caddy list-modules` still contains
`http.handlers.rate_limit` before the image is accepted. A clean build therefore
downloads about 51 MB over HTTPS in seconds, needs no Go toolchain or Go build
cache, and does not leave a multi-GB build cache on the VPS; the download uses
`curl --retry` for transient network failures. If the checksum check fails,
upstream has rebuilt the artifact or moved to a newer Caddy version: do not
bypass the checksum. Review the new `caddy version` and `caddy list-modules`,
then update the pinned Caddy version and platform checksums in
`docker/caddy/Dockerfile` together.

Changing only `docker/caddy/Caddyfile` or `docker/caddy/sites.caddy` does not
rebuild the image; both files are bind-mounted read-only, so recreate the
container with `docker compose up -d --no-build caddy` (or `make caddy-up`).
For a co-hosted central Caddy, recreate that container instead (see
[Co-hosting Atlas through an existing Caddy edge](#co-hosting-atlas-through-an-existing-caddy-edge)).
Rebuild the image
with `docker compose build caddy` only after changing `docker/caddy/Dockerfile`;
BuildKit caches the verified download layer, and `--no-cache` requires fetching
the ~51 MB binary again. The Caddy build needs roughly 50-100 MB of free disk
space at peak, far less than the study image.

Check free space before and during a rebuild:

```bash
df -h /
docker system df
du -xhd1 / | sort -h
```

When a build fails with `No space left on device (os error 28)` during
`uv sync`, the BuildKit layer store and builder cache have filled the root
filesystem. The study Dockerfile installs dependencies from a build-local
hardlinked `uv` cache and deletes that cache in the same layer, so the
dependency files are stored once in `/app/.venv` and no persistent `uv` cache
mount is added to the builder cache. The dependency layer is still safe to
rebuild after freeing build cache. Reclaim only build artifacts first:

```bash
docker builder prune -f --min-free-space=5g
docker image prune -f
```

`docker builder prune --min-free-space=5g` removes build cache until at least
5 GB is free; older Docker versions can use `docker builder prune -f` instead.
`docker image prune -f` removes only dangling images, not tagged images,
containers, or volumes. On a Docker daemon shared with other projects, this may
reduce other projects' build-cache hit rate, so prefer the `--min-free-space`
form when available.

#### When the builder prune reports 0B reclaimable

If `docker builder prune -f --min-free-space=5g` returns `Total: 0B` while
`docker system df` shows a large Build Cache, do not run destructive global
cleanup. Diagnose the builder, daemon state, and filesystem first:

```bash
df -h /
df -ih /
docker version --format 'client={{.Client.Version}} server={{.Server.Version}} api={{.Server.APIVersion}}'
docker info --format 'driver={{.Driver}} root={{.DockerRootDir}} live-restore={{.LiveRestoreEnabled}}'
docker buildx ls
docker buildx du
docker buildx du --verbose | tail -n 30
sudo du -xhd1 /var/lib/docker 2>/dev/null | sort -h
sudo du -xhd1 /var/lib/containerd 2>/dev/null | sort -h
docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}'
```

Check `df -ih /` as well as `df -h /`: `No space left on device (os error 28)`
can also mean inode exhaustion. Then check why the cache is not reclaimable:

- `docker buildx ls` shows the current builder and any `docker-container`
  builder. `docker builder prune` acts on the `default` builder; if Compose used
  another builder (`*` marker or `BUILDX_BUILDER`), inspect and prune that
  builder explicitly with `docker buildx du --builder NAME` and
  `docker buildx prune --builder NAME -af`.
- Always try the `--all` form before concluding cache cannot be freed:
  `docker buildx prune --builder default -af`. It removes build-cache records
  only, never images, containers, or volumes. (`--min-free-space` without
  `--all` can leave internal or cache-mount records behind.)
- If `docker buildx du` lists records as reclaimable but the prune still frees
  `0B`, the records may be shared with existing images; removing unused images
  (below) releases them.
- If `docker buildx du` shows a large `Total` with `Reclaimable: 0B` and every
  record in use while no build is running, the embedded BuildKit daemon is
  holding stale references from an interrupted build. A build cancelled or
  failed mid-`RUN` (such as `uv sync` hitting `ENOSPC`) can pin cache records
  in memory until the Docker daemon restarts. This is a known BuildKit failure
  mode with long-lived daemons; explicit prunes return `0B` until the daemon
  releases the references.

Before restarting Docker on a shared host, inspect what will be affected:
restarting the daemon interrupts every project's containers unless
`live-restore` is enabled, and containers with a restart policy other than
`unless-stopped`/`always` do not come back automatically.

```bash
docker info --format 'live-restore={{.LiveRestoreEnabled}}'
docker ps --format '{{.Names}}\t{{.Image}}\t{{.Status}}'
docker ps -q | xargs -r docker inspect --format '{{.Name}} {{.HostConfig.RestartPolicy.Name}}'
pgrep -af 'docker.*build|buildkit|buildx|compose' || true
```

Coordinate a maintenance window with the owners of the other running containers
before restarting the daemon. Only after confirming that no build is still
running and that `docker buildx du` shows stale in-use records, restart Docker
and prune the released cache:

```bash
sudo systemctl restart docker
docker buildx du | tail -n 4
docker buildx prune --builder default -af
df -h /
```

Enable `live-restore` in `/etc/docker/daemon.json` only during a planned
maintenance window; applying it requires a daemon restart and does not protect
containers during the restart that enables it.

If build cache alone is not enough, list images that are not referenced by any
container (including stopped containers). `docker image prune -af` removes only
images with no container at all; it does not remove containers or volumes, but
on a shared VPS it can delete images for stopped projects, forcing them to
re-pull or rebuild. Review the list and get approval from the other project
owners before removing anything:

```bash
docker ps -a -q | xargs -r docker inspect --format '{{.Image}}' | sort -u > /tmp/used-image-ids
docker image ls --no-trunc --format '{{.ID}}\t{{.Repository}}:{{.Tag}}\t{{.Size}}' \
  | sort > /tmp/all-images
while IFS=$'\t' read -r id ref size; do
  grep -qxF "$id" /tmp/used-image-ids || printf '%s\t%s\t%s\n' "$size" "$ref" "$id"
done < /tmp/all-images | sort -h
```

After reviewing that list, remove only the approved images with
`docker image rm <image-id>` or, if all listed images are safe to drop, run
`docker image prune -af`. `docker image prune -f` (without `-a`) only sees
dangling images and is therefore often not enough on a host with tagged images
from stopped projects. Also check host-level reclaimable files without touching
other projects' data: `sudo apt-get clean` and, if logs are large,
`sudo journalctl --disk-usage` / `sudo journalctl --vacuum-size=200M`.
Check `/var/lib/docker/containers` sizes before touching any container log; do
not delete files under other projects' volumes.

Never run `docker compose down -v`, `docker volume prune`, `docker system
prune --volumes`, or delete `/var/lib/docker/volumes` on a shared host: those
commands can destroy the Atlas database/wiki/backups or other projects'
volumes. To recover a failed build, prune only build cache, then build and start
one service at a time:

```bash
df -h /
docker system df
docker builder prune -f --min-free-space=5g
docker image prune -f
docker compose build study
docker compose build sandbox
docker compose up -d --no-build
docker compose build caddy
docker compose up -d --no-build caddy
```

The study build needs roughly 3-5 GB of free space at peak even with the
hardlinked `uv` cache reduction, and the final image is about 2 GB. The Caddy
build is much smaller (a ~51 MB prebuilt binary download and no Go build
cache). If the root filesystem cannot keep roughly 3-5 GB free space alongside
the other projects for the study build, stop retrying that build and choose a
capacity fix:

- Grow the VPS root disk at the provider and extend the partition/filesystem
  (`growpart` plus `resize2fs` or `xfs_growfs` as appropriate).
- Attach a separate volume and move Docker's `data-root` to it. This affects
  every project on the host, requires stopping Docker and copying
  `/var/lib/docker` (and any containerd state), and requires a maintenance
  window. Do not move it while containers are running.
- Build the study image on a machine or CI runner with enough disk and transfer
  it. The VPS still needs about 2-3 GB free to load it:

  ```bash
  # On the build host (match the VPS Linux architecture, usually amd64):
  docker build --platform linux/amd64 -t atlas-study:0.1.0 .
  docker save atlas-study:0.1.0 | gzip > /tmp/atlas-study-0.1.0.tar.gz
  scp /tmp/atlas-study-0.1.0.tar.gz user@Adssey:/tmp/

  # On the VPS:
  gunzip -c /tmp/atlas-study-0.1.0.tar.gz | docker load
  ```

  To avoid writing the compressed archive on the VPS at all, stream it:
  `docker save atlas-study:0.1.0 | gzip | ssh user@Adssey 'gunzip | docker load'`.
  The small `sandbox` and `caddy` images can still be built locally.

Watch `docker compose ps -a` between steps; a failed `study` build leaves no
running study container, and `docker compose up -d --no-build` recreates the
stack once `atlas-study:0.1.0` and `atlas-sandbox:0.1.0` exist locally.

## Ports and networks

| Service | Address | Network |
|---|---|---|
| `caddy` | public TCP 80/443 when the Caddy edge is started | `edge` |
| `study` | `http://127.0.0.1:8000` | `edge`, `data`, `sandbox` |
| `gateway` | `http://127.0.0.1:18789` (Control UI), `http://127.0.0.1:18790` (widget sandbox) | `edge` |
| `router` | `http://127.0.0.1:20128` | `edge` |
| `db` | no host port | `data` (internal) |
| `worker` | no host port | `data` (internal), `edge` (egress only) |
| `sandbox` | no host port | `sandbox` (internal, no internet) |
| `migrate` | one-shot, no port | `data` (internal) |

`data` is marked `internal: true`, so it has no route to the host or the
internet. The worker also joins `edge` without publishing a port: Docling must
download OCR models on first use, and the optional LlamaParse fallback needs
outbound HTTPS. `sandbox` is also internal and holds only the runner and the
study service; the runner starts exercise containers with no network at all.
Only the runner mounts `/var/run/docker.sock`; the study API, worker, gateway,
and router never do. Application services publish only loopback ports. Do not
change these mappings to `0.0.0.0` for convenience; public HTTPS access is
opt-in through the Caddy edge with exact DuckDNS hostnames (see
[Public deployment with DuckDNS and Caddy](#public-deployment-with-duckdns-and-caddy)).

OpenClaw serves dashboard widgets from a dedicated widget sandbox listener on
Gateway port + 1 (`18790`), separate from the authenticated Control UI on
`18789`. The sandbox listener only serves the isolated widget proxy and public
renderer assets, never Control UI routes or user data. Both ports stay
loopback-only by default; the browser resolves the sandbox origin from
`mcp.apps.sandboxOrigin`.

## Public deployment with DuckDNS and Caddy

The default Compose stack remains loopback-only. For a VPS deployment, the
opt-in `caddy` service in `compose.yaml` publishes TCP 80 and TCP 443,
terminates HTTPS with automatic per-host Let's Encrypt certificates, and serves
only six exact hostnames under one DuckDNS base name. Every other host returns
404 at the edge; the internal `/mcp/{scope}` endpoints are never published.
The `9router.<base>` host exposes only the 9Router dashboard, login, static
assets, and authenticated management APIs needed to configure providers,
models, combos, and API keys; every model inference or compatibility path is
blocked with 404 at the edge. Study, worker, and OpenClaw continue to reach
9Router through the private Compose address `http://router:20128/v1`.

### Topology and public routes

| Public URL | Upstream | Allowed paths |
|---|---|---|
| `https://study.atlas-demo.duckdns.org` | `study:8000` | Study SPA and `/api/*` owner auth, `/login`, `/connect`, `/assets/*`, `/health`, and the SPA's client routes; `/mcp`, `/mcp/*`, `/docs`, `/redoc`, and `/openapi.json` are blocked |
| `https://mcp.atlas-demo.duckdns.org/mcp` | `study:8000` | Exact `/mcp`, `/.well-known/oauth-protected-resource/mcp`, and `/.well-known/oauth-protected-resource` |
| `https://auth.atlas-demo.duckdns.org` | `study:8000` | Exact OAuth metadata and flow endpoints: `/.well-known/oauth-authorization-server`, `/.well-known/openid-configuration`, `/authorize`, `/consent`, `/token`, `/register` |
| `https://ctrl.atlas-demo.duckdns.org` | `gateway:18789` | OpenClaw Control UI, including WebSocket upgrades, with an edge rate limit |
| `https://sandbox.atlas-demo.duckdns.org` | `gateway:18790` | OpenClaw widget sandbox only, on its distinct origin, without frame-blocking headers or a rate limit |
| `https://9router.atlas-demo.duckdns.org` | `router:20128` | 9Router dashboard, Next.js assets, login, and authenticated management APIs (providers, models, combos, keys, settings, usage, and health) with edge rate limits; `/v1`, `/v1/*`, `/v1beta`, `/v1beta/*`, `/api/v1`, `/api/v1/*`, `/api/v1beta`, `/api/v1beta/*`, `/responses`, `/responses/*`, `/codex`, `/codex/*`, `/systemone`, and `/systemone/*` return 404 |

The Caddy edge adds `Strict-Transport-Security` with
`max-age=31536000; includeSubDomains`, `X-Content-Type-Options: nosniff`,
`Referrer-Policy: strict-origin-when-cross-origin`,
`Permissions-Policy: camera=(), microphone=(), geolocation=()`, and removes the
`Server` header. Study, MCP, auth, Control UI, and 9Router responses also send
`X-Frame-Options: DENY`; the widget sandbox deliberately omits that header,
`frame-ancestors`, and `Content-Security-Policy` so its iframe works on the
Control UI origin. `/openapi.json` and interactive `/docs` and `/redoc` stay
disabled by default in the Study service as well as blocked at Caddy.

On `https://9router.atlas-demo.duckdns.org`, the dashboard's own login is the
authorization boundary for management APIs. `/api/health` and the bootstrap
`/api/init` ping are unauthenticated; management endpoints such as `/api/keys`,
`/api/combos`, `/api/providers`, `/api/models`, `/api/settings`, and
`/api/usage/*` require the 9Router session cookie. The public host never
proxies an OpenAI-compatible inference request: both the root aliases
(`/v1/*`, `/v1beta/*`, `/responses`, `/codex/*`, `/systemone`) and their
`/api/v1/*` and `/api/v1beta/*` implementations return 404 before reaching
9Router. The loopback publication `127.0.0.1:20128` and the Compose URL
`http://router:20128/v1` remain available for local fallback and internal
Study, worker, and OpenClaw traffic.

### Prerequisites

- A VPS with Docker Engine and Compose v2, and an SSH login that can run
  `docker compose` in the repository checkout.
- A free DuckDNS base such as `atlas-demo.duckdns.org` whose IPv4 A record
  points at the VPS. DuckDNS resolves the `study`, `mcp`, `auth`, `ctrl`,
  `sandbox`, and `9router` sub-subdomains to the same IPv4 address. A DNS label
  may start with a digit, so `9router` is a valid hostname label for DuckDNS and
  Caddy.
- Inbound TCP 80 and TCP 443 reachable from the internet. TCP 80 is required
  for the Let's Encrypt HTTP-01 challenge and HTTP-to-HTTPS redirects; TCP 443
  serves HTTPS. Do not open ports 8000, 18789, 18790, or 20128 publicly.
- The stack initialized with `make init` and started with `make up` or
  `make dev`.

### Point DuckDNS at the VPS and open the firewall

Run the DuckDNS update once from the VPS (or any machine) to publish the VPS
IPv4 address. Keep the token out of Git and shell history where possible:

```bash
curl "https://www.duckdns.org/update?domains=atlas-demo&token=<YOUR_DUCKDNS_TOKEN>&ip=<VPS_IPV4>"
```

Replace `atlas-demo` with your DuckDNS subdomain name, `<YOUR_DUCKDNS_TOKEN>`
with the token shown in the DuckDNS account, and `<VPS_IPV4>` with the VPS
address. Do not commit the DuckDNS token to `.env`, this repository, or docs.
Verify that the base and all six names resolve to the VPS:

```bash
for host in study mcp auth ctrl sandbox 9router; do
  getent hosts "$host.atlas-demo.duckdns.org"
done
```

On a VPS running UFW, allow only the public web ports:

```bash
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw status
```

The Caddy service needs TCP 80 and TCP 443; the loopback application ports stay
closed at the firewall. Keep SSH access restricted to your own administration
addresses or key-based login as usual.

### Configure public origins

Set the DuckDNS base in `.env` and leave the origin variables blank so Study,
worker, and gateway derive the exact public origins:

```text
ATLAS_DUCKDNS_BASE=atlas-demo.duckdns.org
ATLAS_PUBLIC_BASE_URL=
ATLAS_MCP_ORIGIN=
ATLAS_AUTH_ORIGIN=
ATLAS_CONTROL_UI_ORIGIN=
ATLAS_SANDBOX_ORIGIN=
ATLAS_API_DOCS_ENABLED=false
ATLAS_EXTRA_ALLOWED_ORIGINS=
ATLAS_COOKIE_SECURE=auto
```

With `ATLAS_DUCKDNS_BASE` set, blank values resolve as follows:

| Variable | Derived value |
|---|---|
| `ATLAS_PUBLIC_BASE_URL` | `https://study.atlas-demo.duckdns.org` |
| `ATLAS_MCP_ORIGIN` | `https://mcp.atlas-demo.duckdns.org` |
| `ATLAS_AUTH_ORIGIN` | `https://auth.atlas-demo.duckdns.org` |
| `ATLAS_CONTROL_UI_ORIGIN` | `https://ctrl.atlas-demo.duckdns.org` |
| `ATLAS_SANDBOX_ORIGIN` | `https://sandbox.atlas-demo.duckdns.org` |

`ATLAS_PUBLIC_BASE_URL` is used for citation and approval links and for CSRF
and CORS origin checks; `ATLAS_MCP_ORIGIN` is the public MCP endpoint origin
used in OAuth challenges and protected-resource metadata; `ATLAS_AUTH_ORIGIN`
is the OAuth authorization-server origin; `ATLAS_CONTROL_UI_ORIGIN` is added to
the gateway's Control UI allowed origins and is the target of the Study app's
**Open ATLAS** link; `ATLAS_SANDBOX_ORIGIN` is written to
`mcp.apps.sandboxOrigin` for pinned widget iframes. The loopback defaults
remain in place when `ATLAS_DUCKDNS_BASE` is blank or `localhost`. Explicit
non-empty origin values override the derivation after validation as exact
`http(s)` origins with no path, query, or credentials; values are trimmed,
their scheme and host lowercased, and a trailing slash removed so browser
origin checks match. Use `ATLAS_EXTRA_ALLOWED_ORIGINS` only for additional
exact comma-separated origins. The values returned by
`https://study.atlas-demo.duckdns.org/api/config` are the resolved origins.

Compose also derives the gateway's `ATLAS_CONTROL_UI_ORIGIN` and
`ATLAS_SANDBOX_ORIGIN` in the container environment when
`ATLAS_DUCKDNS_BASE` is a public hostname and those variables are blank, so
one-off commands such as `docker compose exec gateway openclaw devices list`
and `docker compose exec gateway openclaw devices approve <id>` validate
`openclaw.json` and work without running the gateway entrypoint. Explicit
origin overrides still win. A blank base leaves the values blank and keeps the
runtime loopback defaults. With `ATLAS_DUCKDNS_BASE=localhost`, Compose fills
`https://ctrl.localhost` and `https://sandbox.localhost`; the gateway
entrypoint recognizes those derived values as unset and still runs with
`http://127.0.0.1:18789` and `http://127.0.0.1:18790`, while explicit
non-derived origin overrides still take precedence.

If you change the public origin variables, recreate Study, worker, gateway,
and Caddy so every process picks up the new values:

```bash
docker compose up -d --force-recreate study worker gateway caddy
```

### Start Caddy and certificates

With the stack running and `ATLAS_DUCKDNS_BASE` set in `.env`, build and start
only the edge:

```bash
docker compose build caddy
docker compose up -d --no-build caddy
```

`make caddy-up` runs the same two commands. Do not use
`docker compose up -d --build caddy` on a disk-constrained VPS; the explicit
build plus `--no-build` start keeps the edge image independent from the
application services. Once the image exists, `docker compose up -d caddy` also
starts only Caddy because its `depends_on` block is intentionally empty.

On first start, Caddy creates its image from `docker/caddy/Dockerfile` if
needed by downloading the checksum-verified prebuilt binary, reads
`docker/caddy/Caddyfile` plus the imported `docker/caddy/sites.caddy`, and
obtains one Let's Encrypt
certificate per exact host using the HTTP-01 challenge. Certificates and
account state persist in the `caddy-data` volume mounted at `/data`; Caddy
configuration state persists in `caddy-config` at `/config`. The Caddy admin
API is disabled (`admin off`), and there is no wildcard certificate: only the
six `study`, `mcp`, `auth`, `ctrl`, `sandbox`, and `9router` names under the
configured base are site addresses. Unknown names hit the `https://` catch-all
and return 404; HTTP requests to the six names redirect to HTTPS, while unknown
HTTP hosts return 404. Caddy's HTTP challenge handler runs before those site
routes, so HTTP-01 validation still succeeds.

Watch certificate issuance and routing errors with:

```bash
docker compose logs -f caddy
```

Once DNS and TCP 80/443 are correct, the six exact hostnames get valid public
certificates on startup without manual certificate commands. If DNS is still
propagating or TCP 80 is blocked, keep the edge off until both are fixed, then
restart it and check the logs.

### Co-hosting Atlas through an existing Caddy edge

If another stack on the VPS already runs a Caddy container on host ports 80/443
(for example an `Adssey` `central-caddy` that serves many other domains), do
not stop that container and do not start Atlas's `caddy` service. Atlas splits
its configuration into a standalone `docker/caddy/Caddyfile` and an import-safe
`docker/caddy/sites.caddy`: the standalone file owns the global options and
`http://`/`https://` catch-all 404 blocks, while `sites.caddy` contains only the
shared snippets, the six exact Atlas site blocks, and their HTTP-to-HTTPS
redirects. A shared central Caddy can import `sites.caddy` and co-host the exact
Atlas hosts without changing how it serves its other domains or its existing
certificates.

Keep the Atlas stack running normally, but leave the Atlas `caddy` service off
(`make up` and `docker compose up -d --no-build` do not start the profile-gated
`public` service, and `make caddy-up` must not be run in this mode). Then:

1. Build the Atlas Caddy image first. The existing central Caddy must run this
   same `atlas-caddy:0.1.0` image instead of stock `caddy:2.8-alpine`, because
   the imported Atlas site blocks use the pinned `caddy-ratelimit` module that
   stock Caddy lacks:

   ```bash
   docker compose build caddy
   ```

   Do not start the Atlas `caddy` service. Point the existing central Caddy
   service in its own Compose project at `image: atlas-caddy:0.1.0` (and
   remove its old stock Caddy image/build settings). Its existing certificate
   and ACME storage under `/data` and `/config` continue to work; switching the
   image does not invalidate issued certificates or account state.

2. Attach the central Caddy container to the external `atlas_edge` network so
   the six imported site blocks can resolve the `study`, `gateway`, and
   `router` upstreams. The Atlas stack creates this network as `atlas_edge`
   (the Compose project name is `atlas`). Persist the attachment in the central
   Compose project, for example:

   ```yaml
   services:
     central-caddy:
       networks:
         - proxy
         - atlas_edge
   networks:
     atlas_edge:
       external: true
       name: atlas_edge
   ```

   The central container must also keep its existing networks such as `proxy`.
   With `docker compose up` for Atlas already running, the one-off command
   `docker network connect atlas_edge <central-caddy-container>` works too, but
   it is lost when that container is recreated.

3. Set `ATLAS_DUCKDNS_BASE` in the central Caddy environment to the same bare
   DuckDNS base as Atlas's `.env` (for example `atlas-demo.duckdns.org`).
   Caddy expands `{$ATLAS_DUCKDNS_BASE:localhost}` while loading the config; if
   the variable is missing on the central container, the imported sites fall
   back to `.localhost` and do not serve the public hostnames.

4. Bind-mount Atlas's `docker/caddy/sites.caddy` read-only into the central
   Caddy container at `/etc/caddy/sites.caddy` alongside its existing Caddyfile
   mount, using the absolute path to this Atlas checkout. For example, add to
   the central service volumes:

   ```yaml
   volumes:
     - /path/to/atlas/docker/caddy/sites.caddy:/etc/caddy/sites.caddy:ro
   ```

5. In the existing central Caddyfile, add one top-level import after its global
   options block and outside every site block:

   ```caddyfile
   import /etc/caddy/sites.caddy
   ```

   Keep the central Caddyfile's own global options, existing site blocks, and
   existing catch-all behavior. Do **not** copy Atlas's global options block or
   its `http://` / `https://` catch-all 404 blocks into the shared Caddyfile:
   those catch-alls would intercept requests for every other domain served by
   the central edge. The central Caddy keeps serving its existing sites and
   certificates, and only the six exact Atlas hostnames and their explicit
   HTTP redirects come from the imported file.

6. Recreate the central Caddy container so it picks up the new image, network,
   environment, bind mount, and Caddyfile. Check its logs for successful config
   load and Atlas certificate issuance. The upstreams are reachable only
   because the central container is attached to `atlas_edge`; if it is missing
   from that network, the config still loads but Atlas hosts return 502.

After changing `docker/caddy/sites.caddy`, validate and recreate the central
Caddy container (not Atlas's `caddy` container). Its existing ACME storage
continues to issue and renew the six Atlas exact-host certificates through the
same HTTP-01 flow. The same topology, path allowlists, security headers,
forwarded-header handling, edge rate limits, and verification checklist above
apply to the co-hosted edge. Set `OPENCLAW_TRUSTED_PROXIES` to the central
Caddy container's `atlas_edge` IP or narrow subnet CIDR as described under
[OpenClaw Gateway trusted proxies](#openclaw-gateway-trusted-proxies), and
recreate `gateway` after changing it.

### Proxy headers, origins, and rate limits

Caddy strips client-supplied `Forwarded`, `X-Forwarded-For`,
`X-Forwarded-Host`, `X-Forwarded-Proto`, `X-Real-IP`, and related forwarding
headers before proxying. It preserves the public `Host`, sets
`X-Forwarded-Proto: https`, sets `X-Real-IP` to the remote peer address, and
lets Caddy's reverse proxy add a sanitized `X-Forwarded-For` for the immediate
peer. The Study container trusts forwarded headers only from loopback and
private Docker networks through `FORWARDED_ALLOW_IPS`; `ATLAS_COOKIE_SECURE=auto`
then marks session and CSRF cookies `Secure` on HTTPS while direct loopback
HTTP keeps working. The gateway still requires `OPENCLAW_GATEWAY_TOKEN`, and
the Study app still requires the owner password with Argon2id hashing, CSRF
tokens, and its own login lockout.

#### OpenClaw Gateway trusted proxies

OpenClaw rejects proxy-shaped requests with HTTP 403
`proxy_attribution_required` unless the immediate proxy source address is in
`gateway.trustedProxies`. The versioned gateway config sets that value from
`OPENCLAW_TRUSTED_PROXIES`. Compose defaults it to `127.0.0.1`, which trusts
only loopback for direct local use on the loopback-published Control UI and
widget sandbox ports. A public Caddy deployment reaches the gateway from the
proxy container's address on the `atlas_edge` network, so set
`OPENCLAW_TRUSTED_PROXIES` in `.env` to that address and recreate `gateway`:

```bash
docker compose up -d --force-recreate gateway
```

For either the standalone Atlas `caddy` service or a shared central Caddy, use
the Caddy container's exact `atlas_edge` IP. If that IP can change when the
container is recreated, use the narrow subnet CIDR of the dedicated `atlas_edge`
Docker network only—never a broad RFC1918 range or `0.0.0.0/0`. Inspect the IP
and subnet on the host:

```bash
docker inspect central-caddy --format '{{range $name, $network := .NetworkSettings.Networks}}{{if eq $name "atlas_edge"}}{{$network.IPAddress}}{{end}}{{end}}'
docker network inspect atlas_edge --format '{{range .IPAM.Config}}{{.Subnet}} {{end}}'
```

Caddy strips incoming client forwarding headers before proxying and adds
sanitized `X-Forwarded-Proto`, `X-Real-IP`, and `X-Forwarded-For` headers. Keep
`trustedProxies` narrow to that proxy source and do not set
`allowRealIpFallback`, because Caddy supplies `X-Forwarded-For`. Do not enable
trusted-proxy authentication either: `trustedProxies` is for client attribution
only and the gateway keeps token auth. The local standalone default
`OPENCLAW_TRUSTED_PROXIES=127.0.0.1` is only for direct localhost use; a
standalone public Caddy deployment must set the Caddy container IP or narrow
`atlas_edge` CIDR too, and changing the value requires recreating `gateway`.

If the central Caddy is recreated and gets a new `atlas_edge` IP, the Control UI
or widget sandbox returns HTTP 403 `proxy_attribution_required`; update
`OPENCLAW_TRUSTED_PROXIES` in `.env` and recreate `gateway`.

The edge rate-limits the Study login handler (`POST /api/auth/login`) per
remote host, and rate-limits the OAuth/auth routes and Control UI per remote
host. The 9Router host gets its own per-remote-host limits: 10 requests per
minute on `/api/auth/login` and 300 requests per minute across the dashboard and
management API. The Study service keeps its database-backed login lockout and
MCP/API protections. MCP requests on the public MCP host use the exact path
allowlist; owner MCP endpoints at `/mcp/{scope}` (for example `/mcp/ada`) remain
internal inside the Docker network and return 404 on the public Study host.
Caddy forwards `X-Forwarded-Proto: https` to 9Router, so 9Router marks its
dashboard auth cookie `Secure` automatically even though its container keeps
`AUTH_COOKIE_SECURE=false` for local loopback development. 9Router's own
internal rate limiter sees the Caddy container address on the Docker bridge;
the per-client edge limit above remains the public rate-limit boundary.

### SSH tunnels for loopback UIs and local fallback

The Study app's loopback port, the OpenClaw Control UI and widget sandbox, and
9Router stay bound to `127.0.0.1`. The 9Router dashboard is reachable through
its public `https://9router.<base>` host, while the other loopback UIs remain
administration fallbacks over an SSH tunnel instead of opening firewall ports:

```bash
ssh -L 8000:127.0.0.1:8000 -L 18789:127.0.0.1:18789 \
  -L 18790:127.0.0.1:18790 -L 20128:127.0.0.1:20128 <user>@<vps>
```

The local forwards include `ssh -L 8000:127.0.0.1:8000` for Study and
`ssh -L 20128:127.0.0.1:20128` for the 9Router loopback fallback. While the
tunnel is open, open `http://127.0.0.1:8000`, `http://127.0.0.1:18789`,
`http://127.0.0.1:18790` (widget sandbox), and `http://127.0.0.1:20128`
(9Router) on the local machine. Normal 9Router administration uses
`https://9router.<base>` without a tunnel; the loopback forward is only for
local maintenance or if the public host is deliberately not used. The public
HTTPS origins may also be used while the tunnel is open, but the loopback ports
are never exposed by the VPS.

### Changing hostnames

To move to a different DuckDNS base (or a different hostname arrangement):

1. Update or create the DuckDNS record and run the update command with the new
   base and VPS IPv4 address; confirm the six names resolve with `getent hosts`.
2. Set the new `ATLAS_DUCKDNS_BASE` in `.env`. Blank origin variables derive
   from the new base automatically; if you set explicit
   `ATLAS_PUBLIC_BASE_URL`, `ATLAS_MCP_ORIGIN`, `ATLAS_AUTH_ORIGIN`,
   `ATLAS_CONTROL_UI_ORIGIN`, or `ATLAS_SANDBOX_ORIGIN` overrides, update them
   to the new exact origins.
3. Recreate the affected services:
   `docker compose up -d --force-recreate study worker gateway caddy`. If the
   edge is co-hosted, update `ATLAS_DUCKDNS_BASE` on the central Caddy
   container and recreate that container instead of `caddy`.
4. Watch `docker compose logs caddy` (or the central Caddy logs) while Caddy
   obtains new Let's Encrypt certificates for the six new exact hostnames. Old
   hostnames are no longer in `docker/caddy/sites.caddy`, so they return 404 at
   the standalone edge or follow the central edge's own fallback; stale
   certificates may remain stored in `caddy-data` or the central storage until
   removed. Clients and friends must use
   the new MCP and auth URLs, and the Control UI and widget sandbox load from
   the new origins. The 9Router dashboard moves to `https://9router.<new-base>`
   as well; Docker-network and loopback router URLs do not change.
5. Keep TCP 80 and TCP 443 open and wait for DNS propagation before retrying
   certificate issuance. No wildcard certificate is needed or issued.

### Verification checklist

Run these checks from a machine outside the VPS network:

- [ ] DNS: `for host in study mcp auth ctrl sandbox 9router; do getent hosts
      "$host.atlas-demo.duckdns.org"; done` returns the VPS IPv4 address for
      every name.
- [ ] HTTP to HTTPS: `curl -sI http://study.atlas-demo.duckdns.org/health`
      redirects to HTTPS, and `curl -sI https://study.atlas-demo.duckdns.org/health`
      returns HTTP 200 with a valid certificate and no browser interstitial.
      Repeat the redirect check for `http://9router.atlas-demo.duckdns.org/`.
- [ ] Study configuration: `curl -fsS
      https://study.atlas-demo.duckdns.org/api/config` returns the derived
      `https://study.atlas-demo.duckdns.org`,
      `https://ctrl.atlas-demo.duckdns.org`, and
      `https://sandbox.atlas-demo.duckdns.org` origins.
- [ ] Edge blocks: `curl -s -o /dev/null -w '%{http_code}\n'
      https://study.atlas-demo.duckdns.org/openapi.json` and the same request
      for `/docs` and `/mcp/ada` return `404`; an arbitrary hostname under the
      base returns `404`.
- [ ] 9Router dashboard: `curl -sI https://9router.atlas-demo.duckdns.org/`
      returns a redirect to `/dashboard` (then `/login` until authenticated),
      and the login page loads with HTTP 200. `curl -s
      https://9router.atlas-demo.duckdns.org/api/health` returns `{"ok":true}`.
- [ ] 9Router model API blocks: requests to
      `https://9router.atlas-demo.duckdns.org/v1/models`,
      `/api/v1/models`, `/v1beta/models`, `/responses`, and `/systemone`
      return `404` at Caddy even with a valid 9Router API key. Internal Study,
      worker, and OpenClaw traffic still uses `http://router:20128/v1`.
- [ ] 9Router setup: open `https://9router.atlas-demo.duckdns.org/`, log in
      with `ROUTER_INITIAL_PASSWORD` from `.env`, configure providers/models and
      any combos, and create an API key. Put it in `ATLAS_ROUTER_API_KEY` in
      `.env`, then recreate `study`, `worker`, and `gateway`:
      `docker compose up -d --force-recreate study worker gateway`.
- [ ] Security headers: `curl -sI https://study.atlas-demo.duckdns.org/health`
      includes `Strict-Transport-Security: max-age=31536000; includeSubDomains`
      and `X-Content-Type-Options: nosniff`, and omits `Server`. The 9router host
      sends the same headers plus `X-Frame-Options: DENY`. The sandbox host
      omits `X-Frame-Options` and `frame-ancestors`.
- [ ] MCP and auth allowlists: `https://mcp.atlas-demo.duckdns.org/mcp` and
      `/.well-known/oauth-protected-resource/mcp` are reachable while other MCP
      paths return 404; `https://auth.atlas-demo.duckdns.org` exposes only the
      listed metadata, authorize, consent, token, and register paths and
      returns 404 for other paths.
- [ ] Owner login: open `https://study.atlas-demo.duckdns.org/`, log in with the
      owner password, confirm **Wiki** loads, and inspect the `atlas_session`
      cookie for `Secure`, `HttpOnly`, and `SameSite=Lax` and the `atlas_csrf`
      cookie for `Secure`. Repeated invalid login attempts hit the edge or
      Study rate limit instead of looping forever.
- [ ] Control UI: click **Open ATLAS** and confirm it opens
      `https://ctrl.atlas-demo.duckdns.org/chat/atlas`; paste
      `OPENCLAW_GATEWAY_TOKEN`. If the first connection reports an unapproved
      device, run `docker compose exec gateway openclaw devices list` and
      `docker compose exec gateway openclaw devices approve <id>`, then retry.
      Send a message and confirm WebSocket streaming works and the origin is
      accepted.
- [ ] Widget sandbox: in a Control UI chat, confirm a pinned mastery widget
      loads inside an iframe from
      `https://sandbox.atlas-demo.duckdns.org` and is not blocked by
      `X-Frame-Options` or `frame-ancestors`.
- [ ] Loopback privacy: from outside the VPS, ports `8000`, `18789`, `18790`,
      and `20128` are unreachable. On the VPS, `ss -ltnp` shows those ports on
      `127.0.0.1`; reach Study through the SSH tunnel above, and reach 9Router
      through `https://9router.atlas-demo.duckdns.org` (or the loopback tunnel
      for local fallback).
- [ ] Local fallback: on the VPS, `http://127.0.0.1:8000` still logs in and
      serves Sources, Wiki, System, and Settings.

### Troubleshooting

| Symptom | Check |
|---|---|
| DuckDNS names do not resolve | Run the DuckDNS update command with the correct domain and VPS IPv4, wait for TTL expiry, and check the A record with `getent hosts` or `dig`. |
| Certificate issuance fails or `caddy` logs HTTP-01 errors | Confirm DNS points at the VPS, TCP 80 and TCP 443 are open with `sudo ufw status`, no other process owns ports 80/443 (or use the co-hosted central Caddy mode if another Caddy does), and the six exact names resolve. Restart `caddy` (or the central Caddy) after fixing DNS/firewall. |
| Login loops back to the login page | Recreate `study`, `worker`, `gateway`, and `caddy` (or the co-hosted central Caddy) after changing `.env`; confirm `ATLAS_COOKIE_SECURE` is `auto` or `true`, `ATLAS_PUBLIC_BASE_URL` matches the HTTPS Study origin, and the request arrives with `X-Forwarded-Proto: https`. |
| Control UI says the origin is not allowed | Confirm `ATLAS_CONTROL_UI_ORIGIN` is the full `https://ctrl.atlas-demo.duckdns.org` origin (or leave it blank to derive it), then recreate `gateway` and reload the tab. |
| Control UI or widget sandbox returns HTTP 403 `proxy_attribution_required` | The proxy source is not in `gateway.trustedProxies`. Set `OPENCLAW_TRUSTED_PROXIES` in `.env` to the Caddy container's exact `atlas_edge` IP (or only the narrow `atlas_edge` subnet CIDR, never a broad range) and recreate `gateway`. If the central Caddy was recreated and got a new `atlas_edge` IP, update the value and recreate `gateway` again. |
| Widget says "This widget could not load" or authorization fails | Confirm the gateway publishes loopback port `18790`, `ATLAS_SANDBOX_ORIGIN` resolves to `https://sandbox.atlas-demo.duckdns.org`, Caddy proxies the sandbox host to `gateway:18790`, and the sandbox response has no `X-Frame-Options` or `frame-ancestors`. |
| A valid Study page or API path returns 404 | Check the exact path allowlist in `docker/caddy/sites.caddy`; `/mcp/*`, `/docs/*`, `/redoc/*`, and `/openapi.json` are intentionally blocked on the Study host. Recreate `caddy` (or the co-hosted central Caddy) after editing `sites.caddy`. |
| Requests get HTTP 429 | The Caddy edge or Study login limiter is protecting the route. Wait for `Retry-After` and retry; do not disable the rate limit for public login, 9Router login, or Control UI routes. |
| 9Router dashboard is unreachable | Confirm `9router.<base>` resolves to the VPS, Caddy has a valid certificate and its `9router` site block from `docker/caddy/sites.caddy`, and `docker compose logs caddy router` (or the central Caddy logs) shows the proxy reaching `router:20128`. Recreate `caddy` or the co-hosted central Caddy after editing `sites.caddy`. |
| 9Router `/v1/*` or `/api/v1/*` returns 404 publicly | That is expected: public model API paths are blocked at Caddy. Use `http://router:20128/v1` from Study/worker/OpenClaw or the loopback SSH forward for local checks. |
| Unknown host or path leaks through | Confirm `docker/caddy/sites.caddy` still has explicit site blocks for only the six names and no catch-alls, and that standalone `docker/caddy/Caddyfile` keeps the `http://`/`https://` 404 catch-alls; never import those catch-alls into a shared central Caddyfile. Then check `docker compose logs caddy` or the central Caddy logs. |

## Friend OAuth connections

Each approved OAuth client is one connection on a friend key. Access tokens last
one hour; refresh tokens last 30 days and rotate on every use. Presenting an
already-used refresh token revokes that connection (`oauth.refresh_reuse` in the
audit log), and the friend has to connect again.

Narrowing a key's courses applies to its tokens at once. Added courses need a new
authorization. Revoking or expiring the key stops every connection immediately.
Expiry is permanent for existing credentials: extending an expired key does not
make its old tokens or connections work again, so issue a new key if access is
still needed, and revoke a key you no longer trust. Revoke a single connection
in Settings or with:

```bash
atlas friend-key-connection-list KEY_ID
atlas friend-key-connection-revoke KEY_ID CONNECTION_ID
```

Clients register themselves in one of three ways: a Client ID Metadata
Document (the `client_id` is an https URL that the study service downloads, so
it needs outbound https), Dynamic Client Registration at `/register` (limited to
10 per address and 100 overall per hour), or `atlas oauth-client-create`.
Loopback `http` redirect URIs match on any port; all others must match exactly.

Each friend key may make 60 requests a minute to the MCP endpoint
(`ATLAS_FRIEND_RATE_LIMIT_PER_MINUTE`), shared by the key and its OAuth
connections; above that the answer is `429` with `Retry-After`. Token lifetimes
are `ATLAS_OAUTH_ACCESS_TOKEN_SECONDS` and `ATLAS_OAUTH_REFRESH_TOKEN_SECONDS`.
The audit log records tool calls, rate-limit denials, key and connection changes,
and rejected credentials (at most 10 per address every five minutes).

Rate-limit and rejected-credential abuse-limiter buckets are held in process
memory: they are per Study process and reset on reload or restart. Dynamically
registered OAuth clients, expired authorization codes, and expired or revoked
OAuth tokens and connections are not currently purged from the database.

## Code sandbox

`make dev` and `make up` build `atlas-sandbox:0.1.0` from
`docker/sandbox/Dockerfile`. The image contains the runner process, pytest, the
hidden exercise tests, and the runtime guard. It is separate from the large
`atlas-study` image, so code changes do not rebuild Docling or PyTorch.

The runner accepts only `POST /v1/run` with `exercise_id` and `code`. An unknown
exercise is rejected before Docker is called. A run creates a fresh container
with no network, a read-only root, non-executable tmpfs workspaces, uid/gid
65534, all capabilities dropped, `no-new-privileges`, and CPU, memory, PID, and
wall-clock limits. The defaults are 15 s of execution, 256 MB of memory, 0.5
CPU, 64 PIDs, and 8 KB of source code; Compose exposes them as
`ATLAS_SANDBOX_*` settings. Tutor agents reach the same runner through the
own-course `sandbox_run` MCP tool and receive only the sanitized result. That
tool is a practice dry run: it never creates a quiz attempt or changes mastery.
Code quiz grading goes through `quiz_grade`, not `sandbox_run`, and the
OpenClaw agent sandbox is never used for grading.

Check the runner from inside the sandbox network:

```bash
docker compose exec sandbox python -c \
  "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8090/health').read().decode())"
```

Health reports the number of registered exercises and whether the Docker socket
is reachable. Runner logs include the exercise ID, status, test counts, and
duration, but never hidden test source or raw pytest output. After adding or
changing an exercise, rebuild and recreate the sandbox:

```bash
docker compose build sandbox
docker compose up -d sandbox
```

The runner needs the Docker socket, which is root-equivalent on the host. Treat
that service as part of the trusted computing base, keep it unpublished, and do
not add secrets or mounts to it. Exercise containers are the untrusted boundary
and always run as the `nobody` user with no host mounts.

## Source storage and ingestion

Uploaded files are immutable and content-addressed by SHA-256. The API writes
them to `ATLAS_SOURCE_DIR` (the shared `sources` volume in Compose) and the
worker reads the same path. The database stores the relative path, hash, size,
media type, version, and per-page extraction state.

The study app's **Sources** page groups active latest versions into collapsible
tutor sections in the fixed order ADA, EULER, TURING, CODD, SHANNON, BERNERS,
with counts and remembered collapse state; empty tutors stay hidden unless
selected. The toolbar filters by title/filename metadata search and by tutor,
document type, format, status, and sensitivity, storing the view in the URL. The
**Add sources** dialog handles single or multi-file import with drag-and-drop,
the pre-upload table, defaults and per-file overrides, independent per-file
progress/retries, and duplicate **Skip** / **Add as new version** choices;
completed batches are hidden and no completion link is rendered. The **Trash**
tab lists one entry per trashed document with metadata, version information,
**Restore**, and **Delete permanently**; there is no Empty Trash or bulk source
action.

- Single-file uploads cannot reuse existing bytes; the API returns
  `source.duplicate` with the existing source ID. Batch imports record
  content-hash duplicates as per-file `duplicate` rows instead; each file is
  resolved separately as **Skip** (`skipped`) or **Add as new version** (a new
  `sources` row on the existing document with the next version, superseding
  older versions only after the new source is ready). Decisions persist across
  reloads and retries.
- Batch imports create one `source_batches` row and one `source_batch_items` row
  per file before any worker runs, so progress and errors survive reloads.
  Empty, unsupported, oversized, and invalid-metadata files are recorded as
  failed rows without failing the batch. Stored files enqueue independent
  `source.ingest` jobs; a failed item can be retried from its already stored
  file without restarting successful files. A batch is not complete while any
  item's ingest job is queued or running, including a scheduled worker retry,
  or while any duplicate item is still awaiting a decision.
- Replacing a source creates a new row with the next version and the same
  document ID. Older versions become `superseded` only after the new version is
  ready, so citations keep resolving during conversion.
- Retry and re-ingest create a new queued job that points at the already stored
  file. No re-upload is needed.
- Moving a document to Trash sets `trashed_at` across all versions, cancels
  queued or running ingestion jobs, and hides the document from active
  `GET /api/sources` results, source search and retrieval, embeddings, Wiki
  browse/search, and MCP source and assessment reads. `GET /api/sources/{id}` and
  page endpoints still resolve old citations for a read-only **In Trash** viewer.
  Restore clears the shared state, returns each version to its prior lifecycle
  state, requeues incomplete or failed ingestion, republishes the generated wiki
  source page, and restores active visibility and indexes. Trash and Restore
  write audit rows visible through System.
- Permanently deleting a trashed document is per item only; there is no Empty
  Trash. The purge removes all versions, source pages, chunks, embeddings, and
  nullable batch links (`source_id` and `duplicate_source_id`), cancels
  outstanding ingestion jobs, and deletes the generated wiki source page's
  Markdown, index rows, database mirror, and Git deletion commit. Stored blobs
  are content-addressed, so a blob is deleted only when no remaining source
  version or pending batch item references the same content; skipped batch
  duplicates do not retain it. Batch items whose source was purged lose their
  nullable links and keep their history; skipped duplicates keep the skipped
  state. If any
  other wiki page cites a version of the document as evidence, the purge returns
  `409 source.purge_blocked` with the citing page titles/identifiers and changes
  nothing; the generated source page itself is excluded from that check, and
  retrying after removing citations succeeds. Historical quiz attempts and
  review citations remain stored and resolve with unavailable evidence instead
  of breaking. Purge failures leave the trashed document intact for retry, and
  successful purges write `source.purge` audit rows visible through System.
- Editing metadata on an active source updates `title`, `course`, `kind`, and
  `sensitivity` across every version of the document. Stored bytes, SHA-256
  hash, media format, and version number never change. Trashed sources reject
  edits with `409 source.trashed`. Invalid title, course, kind, and sensitivity
  values return explicit `source.invalid_*` errors, malformed payload shapes
  (unknown fields or non-boolean acknowledgement) return the standard
  `validation_error`, and a payload without title, course, kind, or sensitivity
  returns `source.invalid_metadata`. Each successful change writes a
  `source.metadata_update` audit row with actor and before/after values,
  including course, and a no-op edit writes none. Title and kind changes refresh
  the generated wiki source page and evidence in place with the same page
  identity. A course change updates every version's tutor placement and moves
  the generated wiki source page to `<course>/sources/` under the new course
  namespace (collision-safe slug), preserving created time, status, evidence,
  and Git history; prior page ids and paths are appended to the page's
  frontmatter `aliases` so old links, lookup by alias id/path, and old
  `/wiki/:pageId` URLs resolve or redirect to the current page across index
  rebuilds, restarts, and repeated moves. The UI replaces an old
  `/wiki/:pageId` URL with the canonical page id after alias resolution.
  A sensitivity change requires `sensitivity_acknowledged: true` or returns
  `422 source.sensitivity_ack_required`. Tightening to `personal` or `restricted`
  immediately withdraws the generated wiki page (keeping Markdown and Git
  history) and removes chunk and page embeddings; the source stays available to
  owner-local full-text search and excluded from MCP/chat. Loosening back to
  `course` republishes the page and queues missing embedding indexing. Wiki
  synchronization failures fail closed with `503 source.metadata_sync_failed`
  and roll back the edit, audit row, and embedding purge. Embedding refresh
  failures are logged and queued for background backfill without reverting the
  committed edit.
- Personal and restricted sources are converted locally only. LlamaParse is
  called only for failed pages of `course` sources, and only when
  `LLAMA_CLOUD_API_KEY` is set in `.env` and the runtime fallback flag is
  enabled.
- The quality gate combines text length, alphanumeric content, language
  detection, and Docling's per-page confidence. The threshold comes from the
  ingestion job snapshot. Pages whose fallback text still fails the gate stay
  `failed`; confidence alone never marks a page ready.
- A successful ingestion publishes one near-verbatim wiki source page per
  `course`-sensitivity document under `<course>/sources/`. `personal` and
  `restricted` sources are never copied into the agent-readable wiki. The page
  is auto-approved with `ai_generated: false`; `external` documents keep
  `origin: external`, all other kinds use `origin: official`. Each extracted
  page contributes evidence with the source version id, page number, quote, and
  bounding box.
- Trashing a course document withdraws its generated wiki source page from Wiki
  browse, search, embeddings, and lint while preserving its Markdown, page
  identity, evidence, and Git history. Restore republishes the page with the same
  identity and path. Tightening a source to `personal` or `restricted`
  sensitivity withdraws the generated page in place the same way, and loosening
  it back to `course` republishes it with the same identity. Startup backfill
  skips trashed and sensitive sources, and startup reconciliation withdraws
  pages left behind by migrated Trash rows.
- Startup backfills a source page for any ready non-trashed course source that
  predates the wiki. A wiki or Git failure does not mark the converted source
  failed; it stays searchable and is retried by the next backfill.
- Re-ingesting the same version does not rewrite the page. A new document
  version reuses the same wiki page id and Git history, moves its evidence to
  the new version, and leaves citations held by other pages readable against
  the older version.

Each source has two independent presentation labels:

- **Document type** (`kind`, chosen at upload): `slides`, `td`, `exam`,
  `external`, or `notes`. It describes the document's pedagogical role.
- **Format** (derived from the recorded `media_type`): `pdf`, `docx`, `pptx`,
  `md`, `image`, or `other`. Unknown media types fall back to `other`. The
  mapping is applied during serialization, so there is no stored format column
  and no migration. The Sources page shows both labels as badges and filters by
  either; the filters compose with the Active and Trash tabs. The Trash tab lists
  trashed documents with metadata, version information, Restore, and Delete
  permanently. Source search reuses the same mapping.

Changing the media type therefore changes the displayed format, while changing
the document type changes only the pedagogical badge. Neither affects the stored
file or its SHA-256 identity.

Docling model files live in the `docling-cache` volume. Deleting that volume
forces a fresh download on the next ingestion; the `sources` volume must be kept
with the database because the two are backed up and restored together.

## Wiki storage and history

The Markdown wiki lives under `ATLAS_WIKI_DIR` (the `wiki` volume in Compose,
mounted at `/data/wiki`). Markdown files are the source of truth; PostgreSQL
holds a rebuildable browse and search index. The study service is the only
writer and requires the `git` binary, which the runtime image installs.

The study app's **Wiki** home leads with merged search and keeps URL-backed
query/filter state, grouped Wiki page and Source passage results, browse filters,
and an expandable lint summary. **New note** and **Draft concept** open dialogs
instead of permanent forms. Wiki page views keep edit, propose, approve,
deprecate, revert, evidence, and history, and offer Delete only for eligible page
types after an impact dialog.

```text
wiki/
  index.md
  schema.md
  write-log.md
  ada/
    index.md
    concepts/
    sources/
    syntheses/
    reports/
    notes/
  euler/ ...
```

- Pages use `atlas/wiki/v1` YAML frontmatter. `id` is the stable key and file
  paths may change.
- Every create, update, review decision, and revert is committed to Git with the
  actor, page id, action, and status. Root and course indexes, the schema
  document, and the write log are regenerated in the same commit.
- The write log lists the current write as a `pending` row because a commit
  cannot contain its own hash; earlier writes keep their commit hashes.
- `GET /api/wiki/pages/{page_id}/evidence` resolves every evidence record and
  returns its viewer anchor. It reports a missing source, missing page,
  unreadable quote, or invalid bounding box instead of returning a dead link.
- Lint runs after every write and from **Wiki → Run lint**. It flags invalid
  frontmatter, broken internal links, missing evidence on knowledge pages,
  broken or uncited source-page evidence, orphan pages, and drafts older than
  `ATLAS_WIKI_STALE_DRAFT_DAYS`.
- Approved, deprecated, and withdrawn pages are read-only. Direct editor writes return
  `wiki.page_locked`; the review proposal path arrives with the review queue.
- Wiki pages of type `note`, `concept`, `synthesis`, and `report` can be deleted
  from the page view after a confirmation dialog lists incoming links and
  pending review items. Deletion removes the Markdown file and its index rows
  (links, evidence, embeddings, concepts), withdraws pending review items
  (`withdrawn`), commits the deletion to Git with actor metadata, and writes a
  `wiki.page.delete` audit row visible through System. Other pages keep their
  Markdown links, but links to the deleted page render as “Page deleted”.
  Generated source pages reject deletion with `409 wiki.source_page_not_deletable`
  and follow their source. Git history is the only recovery path; there is no
  Wiki Trash or undo UI.
- `POST /api/wiki/reindex` rebuilds the PostgreSQL index from the Markdown files.
  Startup also reconciles the index, and sync removes rows whose files vanished.
- Do not edit wiki files by hand while the service is running. If you do, call
  the reindex endpoint and run lint; the next service write also reconciles the
  index and commits the external change through Git.
- Back up the `wiki` volume together with the database. The Git repository in
  that volume is the page-content audit trail.

The `write-log.md` and index files are generated support files, not pages. They
are excluded from lint and search.

## Hybrid search and embeddings

`GET /api/search` merges source chunks and wiki pages. PostgreSQL full-text
search (`french` and `english`) and pgvector cosine similarity are fused with
reciprocal rank fusion, then a relative trust and recency boost reorders the
fused results. Draft pages remain visible but rank lower than approved pages.
`GET /api/search/sources` remains the source-only full-text endpoint.

- Course chunks and approved wiki pages are embedded through 9Router with the
  pinned embedding model. `personal` and `restricted` sources are never
  embedded and never appear in MCP results; the owner can still find them
  through the local full-text side of `/api/search` and read them in the study
  UI. An explicit attempt to embed a sensitive source or read one through MCP
  returns a structured error and writes a `sensitivity.blocked` audit row.
- Vectors are cached in `embedding_cache` by content hash and model, so an
  unchanged chunk or page is not sent to the provider again.
- Chunk and wiki-page vectors are stored per model. Changing
  `ATLAS_EMBEDDING_MODEL` queues an `embedding.reembed` job; the previous
  model's index stays queryable until the new index is complete and pinned.
- If the query embedding fails or no index exists, the response sets
  `degraded: true`, includes a stable `degraded_error` (`code`, `message`, and
  `details`), and returns full-text results only. There is no silent model
  fallback.
- Re-indexing unchanged text backfills missing vectors with a `missing`
  re-embed job; ingestion itself still succeeds when the embedding provider is
  unavailable.

The retrieval knobs are optional environment variables:

```text
ATLAS_EMBEDDING_TIMEOUT_SECONDS=30
ATLAS_EMBEDDING_BATCH_SIZE=32
ATLAS_EMBEDDING_MAX_CHARS=6000
ATLAS_HYBRID_RRF_K=60
ATLAS_HYBRID_CANDIDATE_LIMIT=50
ATLAS_HYBRID_MAX_COSINE_DISTANCE=1.0
```

## Runtime ingestion settings

Open **Settings → Ingestion** to edit three non-secret ingestion options without
touching `.env` or restarting the stack:

| Setting | `system_config` key | Default | Constraint |
|---|---|---|---|
| Formula enrichment | `settings.ingestion.formula_enrichment` | `true` | boolean |
| LlamaParse fallback enabled | `settings.ingestion.llamaparse_fallback_enabled` | `true` | boolean |
| Quality threshold | `settings.ingestion.quality_threshold` | `0.5` | `0.0`–`1.0` |

The page shows the effective, code-default, and reset values plus the source:
`Database override`, `Environment`, or `Code default`. **Save** validates and
writes all three values atomically. **Reset** deletes the database overrides and
restores the environment value, or the code default when the environment does
not define one. API writes require a session and CSRF; invalid input changes
nothing and returns `settings.invalid` with per-field codes. An invalid stored
override is ignored with a warning and falls back to the next source.

The worker resolves the effective values when an ingestion job starts, snapshots
them into `jobs.payload.settings_snapshot`, and passes them to the converter,
the quality gate, and the LlamaParse client. A saved change applies to the next
job without a restart; an in-flight or retried job keeps its captured snapshot.

Compose forwards the environment defaults to both `study` and `worker` so the
API's reported reset values and the worker's behavior cannot diverge:

```text
ATLAS_DOCLING_FORMULA_ENRICHMENT=true
ATLAS_INGESTION_QUALITY_THRESHOLD=0.5
ATLAS_LLAMAPARSE_FALLBACK_ENABLED=true
```

Secrets, database credentials, API keys, provider URLs, ports, image digests,
and model assignments are never exposed or edited by this API or page. Model
assignments remain doctor-owned.

## Secrets and permissions

`.env` holds values that container images read from environment variables:
gateway token, 9Router dashboard password, 9Router JWT secret, the optional
router API key, and the optional `LLAMA_CLOUD_API_KEY`. Docker secrets hold the
database password, the application secret key, the initial admin password, and
the restic repository password.

The single internal MCP bearer token is stored in PostgreSQL only as a SHA-256
hash. Issue, rotate, revoke, or inspect it with the operator CLI; the plaintext
value is printed once and changes take effect on the next request without
restarting the study service. Copy the printed token into `.env` as
`ATLAS_MCP_TOKEN` and recreate the gateway; legacy per-scope
`ATLAS_<ID>_MCP_TOKEN` values remain accepted as a fallback. The owner can also
rotate or revoke the token from Settings in the Study app.

```bash
docker compose run --rm study atlas mcp-token-rotate
docker compose run --rm study atlas mcp-token-status
docker compose run --rm study atlas mcp-token-revoke
```

The init script sets:

```text
.env                        mode 600
secrets/                    mode 700
secrets/*.txt               mode 600
```

Compose mounts secrets as root-owned files outside Swarm. The study image starts
as root only long enough for `/usr/local/bin/atlas-entrypoint` to read the
`*_FILE` variables, then drops to the unprivileged `atlas` user with `gosu`.
Study application code never runs as root. The sandbox runner is the exception:
it starts as root because the Docker socket is root-equivalent, while every
exercise container runs as uid/gid 65534 with all capabilities dropped.

Rules:

- Never commit `.env` or `secrets/`; both are in `.gitignore`.
- Do not paste provider keys into `compose.yaml`, agent prompts, or source code.
- Rotate a secret by replacing the file or `.env` value, then recreating the
  affected services.
- Logs must not contain secret values. If a secret is exposed, rotate it.

If the stack reports `cannot read secret file ... Permission denied`, rebuild
the study image so the entrypoint is present, and confirm the service uses
`ATLAS_*_FILE` variables rather than reading the mount directly.

## OpenClaw and 9Router

- OpenClaw Control UI: <http://127.0.0.1:18789> (or
  `https://ctrl.<base>` on a public deployment). Paste
  `OPENCLAW_GATEWAY_TOKEN` from `.env` into the Control UI settings when asked.
  If the first connection reports an unapproved device, list and approve it
  inside the gateway container:

  ```bash
  docker compose exec gateway openclaw devices list
  docker compose exec gateway openclaw devices approve <id>
  ```

  These `docker compose exec` CLI commands work because Compose puts the
  derived public Control UI and sandbox origins in the gateway environment
  when `ATLAS_DUCKDNS_BASE` is a public hostname.
- 9Router dashboard: `https://9router.<ATLAS_DUCKDNS_BASE>` on a public
  deployment (for example
  <https://9router.atlas-demo.duckdns.org>) or the loopback fallback
  <http://127.0.0.1:20128>. Log in with `ROUTER_INITIAL_PASSWORD` from `.env`.
- Configure providers, models, and combos in the dashboard, then create a
  9Router API key. Put it in `ATLAS_ROUTER_API_KEY` in `.env`, then recreate
  `study`, `worker`, and `gateway` so every client picks up the key:

  ```bash
  docker compose up -d --force-recreate study worker gateway
  ```

The public `9router.<base>` host proxies the dashboard and management APIs
only; it returns 404 for `/v1/*`, `/api/v1/*`, `/v1beta/*`, `/api/v1beta/*`,
`/responses`, `/codex/*`, `/systemone`, and their variants. Study, worker, and
OpenClaw use the Compose-only URL `http://router:20128/v1` with
`ATLAS_ROUTER_API_KEY`; never configure a public router URL as
`ATLAS_ROUTER_URL`.

The merged **System** page checks gateway reachability and the 9Router
`/api/health` endpoint. It does not prove that a model works.

The dashboard is internet-facing whenever Caddy and `ATLAS_DUCKDNS_BASE` are
configured. Keep `.env` mode `600` and never commit it; `ROUTER_INITIAL_PASSWORD`
and `ROUTER_JWT_SECRET` are generated as 32-byte hex secrets by
`scripts/init-secrets.sh`. Use a strong unique dashboard password, rotate
`ROUTER_JWT_SECRET` and recreate `router` if it leaks (which invalidates existing
dashboard sessions), and keep the `9router.<base>` hostname unshared if you do
not need remote administration. Caddy's edge rate limits and security headers
are defense in depth, not a substitute for 9Router authentication.

### ATLAS coordinator and course tutors

`docker/openclaw.json` is versioned and mounted read-only into the gateway. It
defines the `ninerouter` provider and seven isolated agents: ATLAS plus ADA,
EULER, TURING, CODD, SHANNON, and BERNERS. OpenClaw state, including each
agent's session database, lives in the `openclaw-state` volume. The prompt
sources are versioned under `docker/openclaw/workspace-<id>`. The
[replication checklist](replication.md) records every course-specific setting
and the EULER verification.

The gateway entrypoint (`docker/openclaw/gateway-entrypoint.sh`) copies those
prompts into the state volume and, for each agent, writes a workspace-scoped
`.mcp.json` containing only that agent's token. OpenClaw merges every enabled
workspace bundle, so every agent can read every course's wiki and source
prefix. Two layers keep writes and assessment reads scoped:

- the study service derives the course from the token and enforces own-course
  access to quizzes, progress, mastery, and review items; ATLAS can read all
  progress, quiz attempts, quizzes (student-safe view), and review items;
- the `atlas-scope-guard` gateway plugin's `before_tool_call` hook blocks write
  and execution tools (`wiki_apply`, `wiki_propose`, `review_submit`,
  `review_decide`, `quiz_generate`, `quiz_grade`, `quiz_progress_save`,
  `sandbox_run`) and assessment reads (`quiz_get`, `quiz_attempts`,
  `quiz_progress_get`, `progress_get`, `mastery_get`, `review_status`) when the
  prefix does not match the calling agent. ATLAS writes only `atlas-atlas__*`
  (syntheses and durable quiz progress through `quiz_progress_save`); each
  tutor writes, runs exercises, and reads assessments only in its own course.
  `review_decide` and `quiz_progress_save` are stricter: they are ATLAS-only,
  so the guard blocks them for a tutor even through that tutor's own prefix,
  and an unknown agent fails closed. Quiz generation and grading stay
  tutor-only; the tutor does not receive `quiz_progress_save`.

The chat-first UI tools are enabled for ATLAS only: `ask_user` (structured
questions and approvals), `show_widget` (inline and pinned mastery widget), and
`progress_card` (quiz-in-progress status, not academic mastery). The ATLAS deny
list removes `group:ui` and explicitly denies `browser`, `screen`, `dashboard`,
`terminal`, `portal`, and `canvas*`; the bare `canvas` alias expands to
`show_widget`, so the glob denies the real canvas tool without re-denying the
widget tool. It also drops the `progress_card` and `update_plan` denies so
`progress_card` stays available. Every tutor denies `group:ui` (including
`show_widget`), `ask_user`, and `progress_card`, and all agents keep shell,
filesystem, web, gateway/config, memory, messaging, automation, and other host
tools denied. `docker/openclaw.json` is read-only in
the container: edit it, run the OpenClaw config tests, then recreate `gateway`.

1. Configure a provider and tool-capable models in 9Router, then create an API
   key and set `ATLAS_ROUTER_API_KEY` in `.env`.
2. Set each `OPENCLAW_<ID>_MODEL` in `.env` to the exact 9Router model ID. The
   default is `atlas-reasoning`. If that route is unavailable, choose another
   model from the 9Router catalog; every model must support tool calling. The
   model entries in `docker/openclaw.json` use a 200k context window and 32k
   output budget, matching the default `atlas-reasoning` route and fitting
   Gemini 3.5 Flash Lite's published 1M / 65k limits. Lower those values when
   selecting a smaller model, or raise `contextWindow` and set `contextTokens`
   if a larger active budget is justified.
3. Issue the single internal MCP token and paste the printed value into
   `ATLAS_MCP_TOKEN` in `.env` (the same value covers every agent's scoped
   endpoint; legacy `ATLAS_<ID>_MCP_TOKEN` values still work as a fallback):

   ```bash
   docker compose run --rm study atlas mcp-token-rotate
   ```

4. Recreate the gateway and confirm the seven agents:

   ```bash
   docker compose up -d --force-recreate gateway
   docker compose exec -T gateway node dist/index.js agents list
   ```

Rotating a token invalidates the old value immediately. Update `.env` and
recreate the gateway after every rotation. The gateway's OpenAI-compatible
endpoint `/v1/chat/completions` runs the same agent path as the Control UI; use
`model: "openclaw/atlas"` for the coordinator or `openclaw/<course>` for a
tutor, authenticated with `OPENCLAW_GATEWAY_TOKEN`.

ATLAS's delegation, language, synthesis, and evidence contract lives in
`workspace-atlas/AGENTS.md`. Each tutor contract lives in
`workspace-<course>/AGENTS.md`: evidence first, source title plus page plus
`citation_url`, reply-language mirroring with `user_profile` for ambiguous
messages, explicit evidence gaps, the four modes, the external-source label
(course sources only; web search and fetch are denied until a search provider is
configured), and the personal/restricted boundary. Do not replace those
instructions with a shorter prompt in a different layer.

### Approvals in chat

Chat is the primary approval path. The study-app **Approvals** page at
`/system/approvals` keeps the tiered queue, full diff, evidence, and decision
actions as the fallback.

ATLAS reads a pending item with `atlas-atlas__review_status`, which returns the
proposal, current and proposed content, diff, evidence status, audit trail, and
an `approvals_url` for the full page. ATLAS summarizes the item, asks
**Approve**, **Reject**, or **Request changes** through `ask_user`, and records
the choice with `atlas-atlas__review_decide`. Reject and Request changes require
a reason; approval is refused while the evidence gate is unsatisfied, returning
`mcp.conflict` with `details.review_error` set to `review.evidence_required` and
a `block_reason` in the error details.
ATLAS links the full Approvals page for exam-critical items or when the chat
summary is not enough.

`review_decide` is ATLAS-only in both layers. The study service rejects the
tool on every non-ATLAS path (for example `/mcp/ada`) and still rejects a legacy
non-ATLAS per-scope token posted to `/mcp/atlas`; the scope guard blocks a tutor
call through its own prefix or the ATLAS prefix and fails closed for an unknown
agent. Each decision writes the existing `review.*` audit row with the actor,
decision, timestamp, and reason, plus an `mcp.review_decide` row and the normal
`mcp.tool_call` metadata.

There is no unsolicited approval push and no daily cron. System shows a
pending-approval badge, and ATLAS mentions pending items only when the student
asks about quizzes or progress.

### Quizzes in chat

ATLAS orchestrates quizzes in the Control UI chat for all four modes:
`multiple_choice`, `numeric`, `short_answer`, and `code`. The course tutor
generates, validates, persists, and grades through the internal MCP token on
its own scoped endpoint.
ATLAS infers the course, concepts, count, difficulty, and mode from the
request, prior context, and mastery (`progress_get` / `mastery_get` when
useful), asks a clarifying question only when the course, concepts, or mode are
genuinely ambiguous, and confirms the inferred setup in one line before
generating.

Generation is a `sessions_spawn` delegation to the matching tutor with
`mode: quiz`. The tutor calls `quiz_generate`, which persists the whole quiz
before the first question is asked. ATLAS reads the quiz through the
student-safe view (`quiz_get` or `quiz_progress_get`): each item's `answer_key`
and `rationale` are withheld while public `starter_code` stays visible. A tutor
reads full detail only for its own course; cross-course tutor reads return
`mcp.forbidden_scope`.

ATLAS asks exactly one question at a time with `ask_user` and sets
`timeoutSeconds` longer than the OpenClaw default of 900 seconds, for example
1800 (the accepted range is 30–3600). Multiple-choice questions show their
choices; numeric and short-answer questions are asked in prose, with a numeric
answer accepted as free text and graded against the stored tolerance; code
questions include public `starter_code` and ask the student to paste a fenced
code block. ATLAS strips the markdown fence and language tag before saving or
grading, so the tutor receives raw code. After every submitted answer ATLAS
calls `quiz_progress_save` with the quiz id, the next `current_item_id`, and
new submitted answers; the server merges them into the persisted answers so a
full-answer retry and an incremental save both stay durable. The durable state
is stored in `quiz_progress` (`started_at`, `updated_at`, current item,
answers). `quiz_progress_save` is ATLAS-only and is not granted to tutors;
`quiz_progress_get` remains readable by a tutor for its own course. Saving
progress validates the answers but never grades, creates a `QuizAttempt`, or
updates mastery. If the `ask_user` wait times out, a turn is cancelled, the
page reloads, or a new session starts, ATLAS calls `quiz_progress_get` (one
quiz, or the in-progress list) and resumes the same quiz from the saved
`current_item_id` and answers without regenerating or regrading.

When every item is answered, ATLAS delegates one final `quiz_grade` call to the
course tutor with the complete answers and elapsed `duration_seconds`. The
tutor records the single attempt and updates mastery once. Numeric items apply
the stored tolerance; short-answer items are graded through the stored rubric
and judge path; code items run the registered exercise in the study sandbox
with hidden tests and record only the attempt. Low-confidence short-answer
grades remain provisional: the grade is not final, `mastery_delta` is empty and
mastery is unchanged, and a `short_answer_grade` review item enters Approvals.
ATLAS explains the provisional state in chat and points the student to
Approvals; only approval applies the mastery evidence. ATLAS reads the result
through `quiz_attempts` and reports overall score, correct/total, duration,
score, rationale, citations (`citation_url` copied unchanged), and mastery
delta per item. Code items expose only sanitized sandbox feedback; raw test
output and hidden tests never cross the agent boundary. The OpenClaw agent
sandbox is never used for grading. The tutor's practice `sandbox_run` tool
remains a dry run in the study sandbox: it never creates an attempt or changes
mastery.

`quiz_attempts` exposes attempt history and detail to ATLAS across courses and
to each tutor for its own course only. Attempts store self-contained snapshot
fields (`course`, `quiz_title`, `tier`, `difficulty`, `quiz_provenance`);
their `quiz_id` becomes null if the quiz row is eventually removed, and old
attempts remain readable through `quiz_attempts` history and detail. Attempt
history and detail are bound to the caller's prefix by the scope guard, and the
study service enforces the effective path scope for tutors.

Exam-critical quizzes remain `pending_review` until every item is approved.
ATLAS checks the status before asking anything: `quiz_get` returns only status
metadata with no items for an unapproved quiz, and `quiz_progress_get` /
`quiz_progress_save` (and `quiz_grade`) return `mcp.conflict` with
`details.status: "pending_review"`. ATLAS tells the student the quiz is waiting
for approval and points to Approvals, where the chat `review_decide` flow or
the full Approvals page can approve every item. For `quiz_item` review items
ATLAS receives `answer_key` and `rationale` redacted in `proposal`, `proposed`,
and `diff`; the Approvals page is the only full view of an exam-critical quiz
item.

### ATLAS delegation smoke tests and audits

Run the six-course delegation smoke after the gateway and study fixtures are
ready:

```bash
make smoke-atlas
```

It uploads or reuses one course fixture per tutor, then exercises the scoped MCP
quiz contract before asking one question per course through ATLAS: tutor
generation and ATLAS student-safe views for numeric, short-answer, and (when
`ada` is included) code modes, durable progress save and resume in a new session
without grading, numeric tolerance, rubric/judge short-answer grading including
the provisional approval path when the judge returns low confidence, code
pass/fail/timeout/violation with sanitized feedback in the study sandbox,
dry-run practice `sandbox_run` with no attempt or mastery change, one final
grading with mastery deltas, attempt history and detail, the exam-critical
review gate, cross-scope isolation, the ATLAS progress-widget prompt contract,
progress snapshot refresh after each graded quiz mode, mastery drill-down, and
absence of a standalone progress archive. Pass `--skip-quiz` to skip those MCP
quiz checks. It checks each cited answer and
reply language, verifies the ATLAS delegation envelope in each child session
(falling back to ATLAS's own `sessions_spawn` call when a gateway
transcript-writer race drops the child session), the `sessions_spawn` and
per-tutor runs in the gateway audit, and the per-scope MCP calls in the study
audit. `make smoke-ada` remains the deeper single-tutor API and browser suite.

Audit commands:

```bash
docker compose exec -T gateway node dist/index.js audit --agent atlas \
  --kind agent_run --json --limit 20
docker compose exec -T gateway node dist/index.js audit --agent ada \
  --kind tool_action --json --limit 20
docker compose exec -T gateway node dist/index.js sessions --agent atlas --json
docker compose exec -T db psql -U atlas -d atlas -c \
  "select created_at, target_id, details from audit_log
   where action = 'mcp.tool_call' order by id desc limit 20"
```

The gateway records agent runs and native tools; the study service records every
MCP call at its own boundary. `mcp.tool_call` rows include the tool, scope,
status, source/page, quiz, and exercise targets, and `mcp.sensitivity_blocked`
errors, but never search text, prompts, credentials, or tool output.
`mcp.quiz_generate` and `mcp.quiz_grade` rows add the course, quiz, attempt, and
grading result. `quiz_progress_save` writes are recorded as MCP tool calls with
the quiz target; they do not create a `QuizAttempt` or a mastery update.
`mcp.review_decide` rows add the review item, kind, target, course, tier,
decision, reason, decided timestamp, and the Git commit when an approval
changed a wiki page; the matching `review.*` row records the same decision on
the item itself.
`mcp.sandbox_run` rows add the course, exercise ID, status, test counts, and
duration without storing the submitted source. `sensitivity.blocked` rows remain
the hard-boundary audit trail.

Common tutor failures:

| Symptom | Check |
|---|---|
| `model_not_found` / HTTP 404 | The matching `OPENCLAW_<ID>_MODEL` must match an enabled 9Router model ID exactly. Recreate the gateway after changing it. |
| HTTP 429 or 503 | The upstream provider is rate-limited or unavailable. The reply fails visibly; retry the same request after the router recovers. Do not substitute a guessed answer. |
| Answer has no citation | Check the `mcp.tool_call` rows for the search/page reads, and confirm the fixture is `course` sensitivity and ready. |
| Wrong tutor answered | Check `agents list`, the ATLAS `subagents.allowAgents` roster, and the `[ATLAS DELEGATION v1]` envelope in the child prompt. |
| ATLAS answers a course question itself | The first tool call must be `sessions_spawn`; use a stronger `OPENCLAW_ATLAS_MODEL` (the default `atlas-reasoning` is recommended), then recreate the gateway. |
| `Cross-scope write blocked` | The agent tried to write through another scope's prefix. ATLAS writes only `atlas-atlas__*`; each tutor writes only its own course. |
| Wrong reply language | A clear latest message always wins. For a formula or other language-neutral message, check the account language in study settings and confirm the agent called its own `user_profile`. |
| Control UI cannot connect | Paste `OPENCLAW_GATEWAY_TOKEN`. Loopback origins are always allowlisted; public access uses the derived `https://ctrl.<base>.duckdns.org` origin or an explicit `ATLAS_CONTROL_UI_ORIGIN`, then recreate `gateway`. |
| Mastery widget card says "This widget could not load" | Confirm the gateway publishes loopback port 18790 and recreate the gateway after Compose or config changes. Public access also needs `ATLAS_SANDBOX_ORIGIN=https://sandbox.<base>.duckdns.org` (or the derived blank value) and the Caddy sandbox host proxying `gateway:18790` without frame-blocking headers. |

### Golden-set evaluation

`make golden-set` is a manual, on-demand quality check for a course tutor. It is
not part of CI and has no pass/fail threshold: provider answers vary between
runs, so the harness records evidence for a human comparison after a model or
prompt change. The target defaults to ADA; pass `COURSE=<code>` for another
course.

The twenty questions, reference answers, citations, difficulty labels, key
points, and concept IDs live in `evals/<course>/golden-set.yaml`. The ADA set is
grounded in the ingested ADA sources `Python Bases et boucles` and
`TP2 Python Fonctions Modules`. The EULER starter set is grounded in the
synthetic source `Mathématiques Appliquées à l'IA — Notes de cours`, committed at
`evals/euler/sources/mathematiques-appliquees-ia.pdf`. See the
[replication checklist](replication.md) for adding a course set.

Validate the set against the live stack without calling a model:

```bash
make golden-set-check                 # ADA
make golden-set-check COURSE=euler    # EULER
```

The check resolves each citation by source title, reads the page through the
study API, and verifies that the quote still appears on that page. It rejects
missing or ambiguous titles, sources that are not ready, sources that are not
`course` sensitivity, missing or unavailable pages, and stale quotes. Fix the
YAML before running.

Run the full set:

```bash
make golden-set
make golden-set COURSE=euler
```

Each question goes through the same Gateway path as the Control UI
(`openclaw/<course>`), with a per-question user key so answers cannot leak
state into the next question. The run saves:

- `evals/<course>/runs/<run_id>.json` — machine-readable answers, citations,
  scores, tools, latency, metadata, and failures.
- `evals/<course>/runs/<run_id>.md` — human-readable report.

Generated runs are gitignored; keep them locally as comparison baselines.

The report shows answer accuracy (all key points matched), mean key-point
coverage, source-page citation validity, the reference-citation hit rate, tool
use from the study `audit_log`, gateway errors, failures, and latency
mean/p50/p95. Saved metadata pins the course, golden-set version and SHA-256,
Gateway selector and provider model, the course's combined prompt-bundle SHA-256
(`AGENTS.md`, `SOUL.md`, and `IDENTITY.md`, in load order), gateway-config
SHA-256, harness version, Git commit, and the per-question model reported by the
gateway session audit.

Tool calls come from the study `audit_log`, whose rows do not carry the
per-question Gateway session key; the harness assigns them by question time
window. Run the harness while nobody else is using that course's tutor so
concurrent calls cannot be attributed to the wrong question.

Compare saved runs:

```bash
uv run python scripts/evaluate_golden_set.py compare \
  evals/ada/runs/<older>.json evals/ada/runs/<newer>.json
```

Re-render one run's Markdown, for example after editing the report renderer:

```bash
uv run python scripts/evaluate_golden_set.py report \
  evals/ada/runs/<run_id>.json --write
```

The former `scripts/evaluate_ada_golden_set.py` path remains as a compatibility
wrapper that defaults to ADA. `--course` selects the golden set, prompt
workspace, model environment variable (`OPENCLAW_<COURSE>_MODEL`), audit actor,
Gateway selector, and runs directory; `--golden-set` overrides the YAML path.

Useful options:

- `--only ada-gs-01 --only ada-gs-14` runs a subset (use the course's own
  question IDs for EULER and other courses).
- `--difficulty hard` runs one difficulty band.
- `--no-audit` skips the study audit and gateway-session lookups, leaving tool
  use empty.
- `--skip-reference-check` runs even when a reference no longer matches.

Exit codes describe the harness, not model quality. `0` means the run was saved
even if answers were wrong; `1` means the harness could not check references,
recorded no answer, or could not read the audit log; `130` means interrupted
after saving completed questions. Do not wire this target into CI as a pass/fail
gate.

Review and revise labels by editing the YAML directly:

- `reference_answer` is shown to the reviewer; scoring uses `key_points`.
- `key_points[].any_of` controls scoring. A question is correct only when every
  key point matches at least one literal phrase, after folding accents, case,
  punctuation, and whitespace. List the French and English phrasings a correct
  answer may use; do not use wildcards or bare single words.
- `citations[]` is the reference evidence. `source_title` must uniquely match a
  live source, `page` must exist, and `quote` must occur on that page.
- `difficulty`, `concept_ids`, and `tags` are labels for slicing and review;
  `concept_ids` must be valid `<course>.concept.<slug>` page IDs, with hyphens
  rather than underscores in the slug.

After editing, bump `version` and `updated_at`, run `make golden-set-check
COURSE=<course>`, then commit the YAML. A version bump changes the metadata of
later runs, so a comparison makes the reference change visible.

## Model doctor

Run the doctor after configuring a provider and `ATLAS_ROUTER_API_KEY` in
9Router, before the first ingestion, and again whenever `ATLAS_CHAT_MODEL` or
`ATLAS_EMBEDDING_MODEL` changes. The model IDs must match the IDs configured in
9Router.

```bash
docker compose run --rm study atlas doctor
docker compose run --rm study atlas doctor --json
```

The same run is available in the study app at **System → Run doctor**. The
command exits `0` when all five checks pass and `1` when any check fails;
`--json` prints the same run and pinned configuration as the API.

The doctor calls only `ATLAS_ROUTER_URL`. It does not try another router,
provider, or model when a check fails. Each check reports pass/fail, the model,
latency, the observed dimension where relevant, a stable code with parameters,
and an English fallback message. The study interface translates that code into
the active language, while raw exception text stays under **Technical details**.

A successful run is stored in `doctor_runs` and pins `chat_model`,
`embedding_model`, `embedding_dimension`, and the run ID in `system_config`.
Later runs compare the configured embedding model and the observed dimension
with the pinned values. Changing the embedding model without a planned re-embed
fails with `embedding_model_changed`; changing the dimension fails with
`dimension_mismatch`. A failed run keeps the previous pinned configuration.

To intentionally switch the embedding model, plan the full re-embed first, then
clear the pinned embedding keys before running the doctor again:

```bash
docker compose exec postgres psql -U atlas -d atlas \
  -c "DELETE FROM system_config WHERE key IN ('embedding_model', 'embedding_dimension');"
```

The re-embed workflow arrives with ingestion; until then this reset is manual.

ATLAS sends an explicit top-level `"stream": false` on every non-streaming
chat-completion request (doctor, drafting, and quiz generation/judging). This
works around a 9Router 0.5.112 combo-routing issue where requests that omit
`stream` can be misclassified and return empty responses. Embeddings requests
are unaffected. `ATLAS_CHAT_MODEL` may be a 9Router combo ID such as
`atlas-reasoning` or a direct model ID; the doctor reports the model 9Router
actually used.

Common failures and fixes:

| Code | Fix |
|---|---|
| `router_unreachable` / `router_timeout` | Start `router`, check `ATLAS_ROUTER_URL`, and inspect router/provider load. |
| `router_auth_failed` | Fix `ATLAS_ROUTER_API_KEY` in `.env`, then `docker compose up -d --force-recreate study`. |
| `chat_failed` / `chat_empty` | Check `ATLAS_CHAT_MODEL` and the provider configured in 9Router. |
| `tool_failed` / `tool_missing` / `tool_invalid_arguments` | Check the provider, then choose a model with reliable tool calling in 9Router. |
| `json_failed` / `json_unsupported` / `json_invalid` | Check the provider, then choose a model that supports strict `response_format` `json_schema`. |
| `embedding_failed` / `embedding_invalid` | Check `ATLAS_EMBEDDING_MODEL` and the embedding provider. |
| `embedding_model_changed` | Keep the pinned model, or plan a full re-embed and clear the pinned embedding keys before switching. |
| `dimension_mismatch` | Keep the pinned model, or plan a full re-embed before changing `ATLAS_EMBEDDING_DIMENSION`. |
| `dimension_unverified` | Fix the embedding failure first; the dimension cannot be trusted. |

`ATLAS_EMBEDDING_DIMENSION` is optional. Leave it empty to let the first
successful run pin the observed dimension; set it only when you want to enforce
a known value explicitly. It does not bypass the embedding-model change guard.

OpenClaw configuration is read-only at
`docker/openclaw.json`; state lives in the `openclaw-state` volume. 9Router state
lives in `router-data`. Postgres data lives in `pgdata`. `docker compose down`
keeps volumes; `docker compose down -v` deletes them.

## Health and logs

```bash
curl -fsS http://127.0.0.1:8000/health
docker compose ps
docker compose logs -f --tail=200 study worker gateway router db sandbox
```

`/health` is an unauthenticated liveness probe. The detailed health snapshot is
authenticated:

```bash
# After logging in through the UI, the page calls GET /api/system/health.
# For a scripted check, use the CSRF + login flow from tests or the UI.
```

Statuses are `ok`, `degraded`, and `down`. A worker heartbeat older than
`ATLAS_WORKER_STALE_SECONDS` becomes `degraded`, then `down`. Gateway/router 401
or 403 responses are reported as `degraded` (reachable, authentication
required); connection failures are `down`.

Structured JSON logs go to stdout and are collected by Docker. Secret values are
redacted by the logging configuration.

## Tests and checks

```bash
make test          # pytest against a real PostgreSQL testcontainer
make lint          # ruff check/format check + frontend typecheck
make typecheck     # mypy + tsc
make e2e           # build SPA, install Chromium, run Playwright login smoke
```

Equivalent direct commands:

```bash
uv sync
uv run pytest
uv run ruff check src tests migrations
uv run ruff format --check src tests migrations
uv run mypy src
cd frontend && npm ci && npm run typecheck && npm run build
cd frontend && npx playwright install chromium && npx playwright test
```

The Playwright smoke test starts `scripts/e2e_server.py`, which launches a
disposable PostgreSQL container, applies the real migrations, starts the real
worker, and serves the built SPA on `127.0.0.1:8010`. Gateway and router point at
a closed port on purpose; the suite asserts API, database, and worker health,
login, session persistence, the sidebar shell and mobile drawer, theme
selection/persistence and Open ATLAS origins, `/system`, ingestion-settings
save/reload/reset, Sources tutor organization and URL-backed filters, Add
sources dialog and batch flows, source citation fidelity across a language
switch, Trash/Restore and permanent deletion, source metadata editing with the
sensitivity confirmation guard and course-move wiki redirects, wiki
search-first home and create dialogs, wiki deletion with impact and
deleted-link state, approvals and review flows, and logout. It uses
the password `atlas-e2e-password` unless `ATLAS_E2E_PASSWORD` is set.

## Pinning and updates

Images are pinned by tag and digest in `compose.yaml`:

- `pgvector/pgvector:pg17`
- `ghcr.io/openclaw/openclaw:2026.9.4`
- `decolua/9router:0.5.112`

There is no auto-update. To upgrade, read the upstream release notes, update the
tag and digest together, rebuild, and rerun migrations, tests, and the browser
smoke. Reverting means restoring the previous digest and the matching volume
state; take a backup first.

## Troubleshooting

**`study` restarts or exits at boot** — check `docker compose logs study`.
Configuration is validated at boot; a missing database password, secret key, or
short `ATLAS_SECRET_KEY` fails fast with a message.

**`/system` shows router `down`** — confirm `docker compose ps router` is
healthy and `curl http://127.0.0.1:20128/api/health` returns `{"ok":true}`. A
blank `ATLAS_ROUTER_API_KEY` is treated as absent; do not send `Authorization:
Bearer ` with an empty value.

**Worker `down`** — confirm the `worker` service is running and that
`ATLAS_WORKER_STALE_SECONDS` is larger than one heartbeat interval. The worker
writes a heartbeat row every few seconds.

**Login rate-limited** — the limit is per username and IP over a rolling window
stored in PostgreSQL. Wait for the window to pass, or inspect the
`login_attempts` table. Do not disable the limit to work around a forgotten
password; reset it with `atlas user-set-password`.

**Migrations fail** — the stack does not auto-destroy data. Inspect
`docker compose logs migrate`, fix the failing revision, and rerun. For a
throwaway local volume only, `docker compose down -v` resets everything.

**Backups fail** — inspect the backup row on `/system` or run
`docker compose run --rm study atlas backup-list`. A missing restic password
secret skips scheduled backups. The encrypted repository lives in the `backups`
volume; `docker compose down -v` deletes it along with the database.

**Restore from backup** — `scripts/restore.sh` tears down the stack, starts a
fresh PostgreSQL container, restores the selected snapshot with the CLI, and
starts the stack again. Configuration is written to `restored-config/` for
review before copying it back. The script rehearses the same CLI path that
`atlas backup-test-restore` exercises non-destructively in the scratch database.

**Port already in use** — stop the other process or change the host side of the
loopback mapping, keeping the container port unchanged. Do not publish a
non-loopback address.

## Out of scope for this slice

The study app is the library and operations surface only: **Sources**, **Wiki**,
**System**, and **Settings**. The chat-first mastery widget and quiz loop live in
ATLAS chat; removed study-app Dashboard, Quizzes, Progress, and Search URLs show
a moved-to-chat notice or redirect to the surviving destination. The health page,
model doctor, source storage, ingestion pipeline, full-text and hybrid source and
wiki search, wiki notes and Git history, Approvals queue, quiz generation, code
sandbox, scoped MCP read and write surface, worker heartbeat, encrypted backups,
restore rehearsals, audit, usage accounting, and the optional public Caddy
edge with DuckDNS are the operational hooks those features extend.
