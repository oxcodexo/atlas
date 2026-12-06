# 25: Backups, restore, audit, usage

**What to build:** The student can recover the database, wiki, sources, and configuration after a failure, and can see who changed what and what the models cost. Backups run on a schedule, restore is tested, and failures are visible on the system page.

**Blocked by:** 01 (Walking skeleton: Compose, login, health), 03 (ADA ingestion and page viewer), 08 (Wiki foundation), 19 (Quiz runner and deterministic grading).

**Status:** ready-for-agent

- [ ] A daily job creates a PostgreSQL dump, a wiki Git bundle, and a restic-encrypted archive of sources and configuration, with 7 daily, 4 weekly, and 3 monthly retention.
- [ ] A restore script rebuilds a clean stack from the latest backup and is exercised in a test.
- [ ] `/system` shows the last backup time, size, status, and the last successful restore test.
- [ ] Audit records auth events, agent writes, review decisions, and quiz grading.
- [ ] Usage records model, tokens, latency, and estimated cost where the router provides it.
- [ ] Logs redact secrets and sensitive values.
- [ ] Tests cover backup creation, restore, audit entries, and redaction.
