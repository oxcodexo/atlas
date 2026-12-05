# ATLAS operations

How to start, inspect, test, and troubleshoot the Phase 0 local stack. Product
behavior is specified in `.scratch/atlas/spec.md`; architecture decisions are in
`docs/adr/`.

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

`init-secrets.sh` copies `.env.example` to `.env` when needed and generates
random values for:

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

Open <http://127.0.0.1:8000>, log in, then open **Système**. A healthy stack shows
API, database, worker, gateway, and router as `ok` with a timestamp.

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

The initial revision creates the `vector` extension, auth tables, jobs, and a
worker heartbeat table. Applying it twice is a no-op. To verify from scratch:

```bash
docker compose down -v
docker compose up --build -d
docker compose run --rm migrate
docker compose run --rm migrate
```

The second `migrate` invocation must succeed without applying a revision. The
pytest suite also runs the real Alembic chain against a fresh testcontainer
database.

## Ports and networks

| Service | Address | Network |
|---|---|---|
| `study` | `http://127.0.0.1:8000` | `edge`, `data` |
| `gateway` | `http://127.0.0.1:18789` | `edge` |
| `router` | `http://127.0.0.1:20128` | `edge` |
| `db` | no host port | `data` (internal) |
| `worker` | no host port | `data` (internal) |
| `migrate` | one-shot, no port | `data` (internal) |

`data` is marked `internal: true`, so it has no route to the host or the
internet. Only loopback ports are published. Do not change these mappings to
`0.0.0.0` for convenience; remote access will use Tailscale Serve later.

## Secrets and permissions

`.env` holds values that container images read from environment variables:
gateway token, 9Router dashboard password, 9Router JWT secret, and the optional
router API key. Docker secrets hold the database password, the application
secret key, and the initial admin password.

The init script sets:

```text
.env                        mode 600
secrets/                    mode 700
secrets/*.txt               mode 600
```

Compose mounts secrets as root-owned files outside Swarm. The study image starts
as root only long enough for `/usr/local/bin/atlas-entrypoint` to read the
`*_FILE` variables, then drops to the unprivileged `atlas` user with `gosu`.
Application code never runs as root.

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

- OpenClaw Control UI: <http://127.0.0.1:18789>. Paste
  `OPENCLAW_GATEWAY_TOKEN` from `.env` into the Control UI settings when asked.
- 9Router dashboard: <http://127.0.0.1:20128>. Log in with
  `ROUTER_INITIAL_PASSWORD` from `.env`.
- Configure providers and create a 9Router API key in the dashboard. Put it in
  `ATLAS_ROUTER_API_KEY` in `.env`, then recreate `study`:

  ```bash
  docker compose up -d --force-recreate study
  ```

The `/system` health page checks gateway reachability and the 9Router
`/api/health` endpoint. It does not prove that a model works. The model doctor
(ticket 02) verifies chat, tool calling, JSON output, embeddings, and embedding
dimension before ingestion is enabled.

OpenClaw configuration is read-only at
`docker/openclaw.json`; state lives in the `openclaw-state` volume. 9Router state
lives in `router-data`. Postgres data lives in `pgdata`. `docker compose down`
keeps volumes; `docker compose down -v` deletes them.

## Health and logs

```bash
curl -fsS http://127.0.0.1:8000/health
docker compose ps
docker compose logs -f --tail=200 study worker gateway router db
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
a closed port on purpose; the smoke test asserts API, database, and worker
health, login, session persistence, `/system`, and logout. It uses the password
`atlas-e2e-password` unless `ATLAS_E2E_PASSWORD` is set.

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

**Port already in use** — stop the other process or change the host side of the
loopback mapping, keeping the container port unchanged. Do not publish a
non-loopback address.

## Out of scope for Phase 0

Backups and restore drills, Tailscale, the sandbox runner, ingestion, the wiki,
MCP endpoints, quizzes, mastery UI, and model doctor automation arrive in later
tickets. The health page and worker heartbeat are the operational hooks those
features will extend.
