# 25: Backups, restore, audit, usage

**What to build:** The student can recover the database, wiki, sources, and configuration after a failure, and can see who changed what and what the models cost. Backups run on a schedule, restore is tested, and failures are visible on the system page.

**Blocked by:** 01 (Walking skeleton: Compose, login, health), 03 (ADA ingestion and page viewer), 08 (Wiki foundation), 19 (Quiz runner and deterministic grading).

**Status:** done

- [x] A daily job creates a PostgreSQL dump, a wiki Git bundle, and a restic-encrypted archive of sources and configuration, with 7 daily, 4 weekly, and 3 monthly retention.
- [x] A restore script rebuilds a clean stack from the latest backup and is exercised in a test.
- [x] `/system` shows the last backup time, size, status, and the last successful restore test.
- [x] Audit records auth events, agent writes, review decisions, and quiz grading.
- [x] Usage records model, tokens, latency, and estimated cost where the router provides it.
- [x] Logs redact secrets and sensitive values.
- [x] Tests cover backup creation, restore, audit entries, and redaction.

## Comments

Implemented in ae4e709 and review fixes in f296ac5.

Verification: `uv run pytest -q` (404 passed), `uv run ruff check src tests migrations scripts`, `uv run ruff format --check src tests migrations scripts`, `uv run mypy src`, `npm --prefix frontend run build`, `docker compose config -q`, and `bash -n` on the restore, init-secrets, and entrypoint scripts. The restore-script test runs `scripts/restore.sh` against a fake Docker binary and asserts the teardown, fresh database, restore, and restart sequence.
