# ADR-0011: Runtime settings allowlist

- Status: Accepted
- Date: 2026-12-06

## Context

Ingestion options such as formula enrichment and the quality threshold are
currently environment variables. Changing them requires editing `.env` and
restarting the stack, which is error-prone for a student who wants to tune
conversion behavior between uploads. A settings page is useful, but exposing the
whole configuration would leak secrets, credentials, provider URLs, ports, image
digests, and model assignments.

The database already has a `system_config` key/value table used by the model
doctor. The worker already creates one ingestion service per job, so it can pick
up settings without a process restart.

## Decision

Expose a small, explicit allowlist of non-secret ingestion settings:

| Setting | `system_config` key | Default | Constraint |
|---|---|---|---|
| Formula enrichment | `settings.ingestion.formula_enrichment` | `true` | boolean |
| LlamaParse fallback enabled | `settings.ingestion.llamaparse_fallback_enabled` | `true` | boolean |
| Quality threshold | `settings.ingestion.quality_threshold` | `0.5` | `0.0`–`1.0` |

- **Storage.** Values live in `system_config` under the namespaced keys above.
  The existing table and JSONB value column are reused; no migration is needed.
- **Precedence.** A database override wins over the environment value, which
  wins over the code default. Reset deletes the database override.
- **Validation.** The API validates the whole ingestion section atomically.
  Invalid values change nothing. An invalid stored override is ignored with a
  warning and falls back to the next source.
- **API and UI.** `GET /api/settings` returns the allowlist with effective,
  default, reset, and source values. `PUT /api/settings/ingestion` saves and
  `DELETE /api/settings/ingestion` resets. Writes require a session and CSRF.
  The `/settings` page has explicit Save and Reset per section.
- **Application.** The worker resolves the effective settings at ingestion job
  start, snapshots them into the job payload, and passes them to the converter
  and LlamaParse client. A saved change applies to the next job without a
  restart; a running or retried job keeps its captured values.
- **Boundary.** Secrets, database credentials, API keys, provider URLs, ports,
  image digests, and model assignments stay in environment or Docker secrets, or
  remain doctor-owned. They are never exposed or edited through this API or page.

Compose forwards the three environment defaults to both `study` and `worker` so
the API's reported defaults and the worker's behavior cannot diverge.

## Consequences

- The student can tune ingestion from the UI without editing files or restarting.
- The settings surface is small and auditable; adding a setting requires code, a
  catalog entry, and tests, not a schema change.
- Study and worker share one resolution module, and per-job snapshots make
  changes predictable for in-flight work.
- The model doctor remains the only writer of model assignments.
- Runtime settings are not secrets and are not backed up separately; they live in
  the database and reset to environment or code values when removed.

## Alternatives considered

- **Keep everything in `.env`:** rejected; it requires a restart and is easy to
  misconfigure.
- **Expose the full configuration model:** rejected; it would leak secrets and
  couple the UI to internal deployment details.
- **Use a new settings table:** rejected; `system_config` already fits and needs
  no migration.
- **Hot-reload the worker:** rejected; resolving at job start with a snapshot is
  simpler and keeps running jobs stable.
- **Let users edit model assignments:** rejected for v1; the doctor owns model
  selection and validates tool calling, JSON output, and embedding dimensions.
