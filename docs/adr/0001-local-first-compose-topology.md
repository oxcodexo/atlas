# ADR-0001: Local-first single-host Compose topology

- Status: Accepted; amended 2026-12-19 by ADR-0016 (gateway widget sandbox loopback port); amended 2026-12-27 by ADR-0018 (opt-in public Caddy edge with DuckDNS hostnames)
- Date: 2026-12-05

## Context

ATLAS must run on one student laptop, keep personal data and credentials local,
and be maintainable by one person. The stack needs PostgreSQL with pgvector, a
Python domain service, a durable worker, OpenClaw agents, and a single model
gateway. A clean machine must reach a working system with one command, without
Kubernetes, a managed queue, or public ingress.

## Decision

Use one Docker Compose project (`compose.yaml`) with six services:

- `db` — `pgvector/pgvector:pg17`, internal to the `data` network.
- `migrate` — one-shot Alembic job on the study image; `study` and `worker`
  wait for `service_completed_successfully`.
- `study` — FastAPI plus the built React SPA, published only on
  `127.0.0.1:8000`.
- `worker` — the same image as `study`, running the Postgres job consumer;
  internal to `data`, with outbound-only access through `edge` so Docling can
  download OCR models and the optional LlamaParse fallback can be reached. It
  publishes no port.
- `gateway` — OpenClaw Gateway, published only on `127.0.0.1:18789`.
- `router` — 9Router, published only on `127.0.0.1:20128`.

Two networks separate concerns: `edge` carries gateway, router, study, and
worker egress; `data` carries study, worker, and db and is marked
`internal: true`. Postgres publishes no host port. Every runtime service image is
pinned by version and digest. Data lives in named volumes (`pgdata`,
`router-data`, `openclaw-state`, `sources`, `docling-cache`). The `sources`
volume is mounted by both `study` and `worker` at the same path so uploads are
visible to conversion; `docling-cache` keeps downloaded models across restarts.

The Python image is multi-stage: Node builds the React bundle, uv installs the
locked Python environment, and the runtime starts as an unprivileged user. A
small root entrypoint loads Docker secrets, then drops to that user with `gosu`;
Compose mounts secrets root-owned outside Swarm, so the app cannot read them
directly.

## Consequences

- `docker compose up --build -d` is the only startup command; migrations are
  ordered by Compose health and completion conditions.
- There is no Redis, message broker, or second database. The job table is the
  queue.
- The topology fits a 16 GB host and one ingestion job at a time.
- Adding a sandbox in Phase 5 means another internal network and service, not a
  redesign of the stack.
- Docker is a hard requirement for the full stack. Backend tests and the
  Playwright smoke test still use testcontainers, so they require Docker too.
- The default stack opens no public port. ADR-0018 later adds an opt-in Caddy
  edge with exact DuckDNS hostnames for public HTTPS access while keeping the
  loopback defaults and 9Router private.

## Alternatives considered

- **Kubernetes or Nomad:** rejected as operational overhead for a single user.
- **SQLite instead of PostgreSQL:** rejected because pgvector, full-text
  configurations, and `FOR UPDATE SKIP LOCKED` are core to retrieval and jobs.
- **Redis/Celery:** rejected; one Postgres queue is enough at this scale and
  keeps the stack smaller.
- **Separate frontend server:** rejected; the study service serves the static
  bundle, so there is no fourth loopback port or CORS surface.
