# 09: Batch duplicate-hash resolution

**What to build:** When a file in a batch has the same content hash as an existing source, the student decides per file whether to skip it or add it as a new version. One duplicate decision never blocks or changes the rest of the batch.

**Blocked by:** 08 (Sources batch import).

**Status:** done

- [x] Batch upload detects content-hash duplicates per file and shows the existing source's title, course, and version.
- [x] Each duplicate file offers exactly two choices: **Skip** and **Add as new version**.
- [x] Skip leaves the existing source untouched and lets the rest of the batch continue.
- [x] Add as new version links the new file to the existing document, increments the version, and supersedes the prior version only after the new source is ready.
- [x] Duplicate choices are per file and persist across retry or reload; there is no batch-wide duplicate decision.
- [x] A duplicate decision does not bypass course, kind, title, or sensitivity validation.
- [x] The existing single-file duplicate behavior remains unchanged outside batch import.
- [x] API, worker, and browser coverage verify duplicate detection, both choices, the version chain, per-file persistence, and isolation from the rest of the batch.

## Comments

Implemented in `b2aa2ac` (`feat(sources): resolve batch duplicate hashes per file`) with review fixes in `cd360fd` (`fix(sources): harden batch duplicate resolution coverage`).

Verification performed:
- `uv run ruff check src tests migrations scripts` — passed
- `uv run ruff format --check src tests migrations scripts` — passed
- `uv run mypy src` — passed
- `uv run pytest -q` — 502 passed
- `npm --prefix frontend run build` — passed (locale parity 944 keys, TypeScript, Vite build)
- `cd frontend && npx playwright test` — 23 passed (including per-file duplicate metadata, exactly two choices, Skip, Add as new version, reload persistence, and sibling batch isolation)
