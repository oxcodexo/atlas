# AGENTS.md

## Agent skills

### Issue tracker

Issues and specs live as local markdown under `.scratch/`. See `docs/agents/issue-tracker.md`.

When a ticket is complete, check its acceptance boxes, set `Status: done`, and append a `## Comments` entry with the commit SHA(s) and verification performed.

### Triage labels

Five canonical labels, defaults kept (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Local development

Do not rebuild the production image for routine code changes. The image is large
because it contains Docling, PyTorch, and model dependencies.

Use the development overlay, which bind-mounts the working tree into the
existing `atlas-study:0.1.0` image. Run `cd frontend && npm ci` once on a fresh
checkout:

```bash
make dev                         # build SPA + sandbox runner image, recreate study/worker
npm --prefix frontend run build  # frontend-only change; refresh the browser
make dev-migrate                 # after adding or changing a migration
```

`compose.dev.yaml` mounts `src/` at `/app/src` with `PYTHONPATH=/app/src`, runs
uvicorn with `--reload`, mounts `frontend/dist/` at `/app/static`, and mounts
`migrations/` and `alembic.ini` into the migrate service. API source edits reload
automatically; worker code changes require
`docker compose -f compose.yaml -f compose.dev.yaml restart worker`.

For frontend HMR, run `npm --prefix frontend run dev` and open
`http://127.0.0.1:5173`; Vite proxies `/api` to the Compose backend.

Rebuild the image with `make up` only when Python dependencies, the Dockerfile,
or other image contents change. The Dockerfile installs Python dependencies
before copying `src/` and uses BuildKit cache mounts, so source-only image
rebuilds reuse the large dependency layer.

`make dev` also builds the small `atlas-sandbox:0.1.0` runner image from
`docker/sandbox/Dockerfile`; that build does not rebuild the study image.
