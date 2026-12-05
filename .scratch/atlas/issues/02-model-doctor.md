# 02: Model doctor

**What to build:** A doctor that proves the configured 9Router can actually support ATLAS: chat, tool calling, JSON output, embeddings, and a usable embedding dimension. It runs from the CLI and from the system page, records the chosen models and dimension, and explains failures instead of silently falling back.

**Blocked by:** 01 (Walking skeleton: Compose, login, health).

**Status:** done

- [x] The doctor runs a chat completion, a tool call, a strict JSON response, an embedding request, and a dimension check against 9Router.
- [x] Each check reports pass or fail with an actionable French message, the model used, latency, and the observed dimension.
- [x] A successful run records the chat model, embedding model, and embedding dimension in the system configuration/status.
- [x] Authentication failure, unreachable router, missing tool support, invalid JSON, and dimension mismatch are distinct, visible failures; no fallback endpoint is attempted.
- [x] `/system` shows the last doctor run, its timestamp, per-check results, and the pinned dimension.
- [x] Tests cover every pass/fail path with a fake 9Router and require no real provider.
- [x] The README or operations notes explain when to run the doctor and how to interpret a failure.

## Comments

- 2026-12-05 — Implemented in `8f33296`; review fixes in `223821a`.
- Verification: `uv run ruff format --check src tests migrations`, `uv run ruff check src tests migrations`, `uv run mypy src`, `uv run pytest -q` (52 passed; fake 9Router, no real provider), `npm run typecheck`, `npm run build`, `npx playwright test` (1 passed), `docker compose config --quiet`, `docker compose build study`.
- Two-axis code review (Standards + Spec) ran against `8f33296`. Fixed the missing `Authorization: Bearer` header, reporting the model that actually answered, embedding-model change detection without re-pinning, missing failure-path tests (`router_timeout`, `chat_failed`, `tool_failed`, `json_failed`, `embedding_failed`, explicit dimension, model change), and the failure-code documentation. No outstanding findings.
