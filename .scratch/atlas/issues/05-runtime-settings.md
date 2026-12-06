# 05: Runtime ingestion settings

**What to build:** The student can change safe ingestion options from the Settings page without editing environment files or restarting the stack. Each section has explicit Save and Reset, shows the effective, default, and source values, and applies to the next ingestion job. Secrets, credentials, provider URLs, ports, API keys, image digests, and model assignments stay outside the UI.

**Blocked by:** 04 (UI language and localized diagnostics).

**Status:** ready-for-agent

- [ ] `Settings` gains `llamaparse_fallback_enabled` (default `true`), and `LlamaParseClient` requires both the API key and this flag before fallback runs.
- [ ] The allowlisted runtime settings are formula enrichment, LlamaParse fallback enabled, and the ingestion quality threshold. They are stored in `system_config` under namespaced keys (`settings.ingestion.formula_enrichment`, `settings.ingestion.llamaparse_fallback_enabled`, `settings.ingestion.quality_threshold`) with no new table or migration.
- [ ] Resolution order is database override, then environment value, then code default. Values are validated on write and on resolve; an invalid stored override is ignored with a warning and falls back to the next source.
- [ ] `GET /api/settings` returns only the allowlisted ingestion section with each setting's effective value, code default, reset value, source (`database`, `environment`, or `default`), and constraints. It never returns secrets, database credentials, provider URLs, ports, API keys, image digests, or model assignments.
- [ ] `PUT /api/settings/ingestion` saves all three values atomically, and `DELETE /api/settings/ingestion` removes the database overrides. Both require an authenticated session and CSRF; invalid input changes nothing and returns structured field errors.
- [ ] The `/settings` page adds an Ingestion section with explicit Save and Reset, effective/default/source display, dirty-state handling, and translated success and error feedback. Reset restores the environment or code value and is visibly explained.
- [ ] Compose forwards `ATLAS_DOCLING_FORMULA_ENRICHMENT`, `ATLAS_INGESTION_QUALITY_THRESHOLD`, and `ATLAS_LLAMAPARSE_FALLBACK_ENABLED` to both `study` and `worker`; `.env.example` documents all three.
- [ ] The worker resolves the effective settings at ingestion job start, snapshots them into the job payload, and passes them to `IngestionService`, `DoclingConverter`, and `LlamaParseClient`. A saved change applies to the next job without a restart, while an in-flight or retried job keeps its captured snapshot.
- [ ] Tests cover precedence, reset, validation, authentication and CSRF, per-job snapshot and retry, formula enrichment reaching Docling, the quality threshold affecting page assessment, fallback disabled with a key present, and no secret or model assignment exposure. Playwright covers save, reload persistence, and reset.
- [ ] README and `docs/operations.md` document the Settings page and the three environment defaults.
