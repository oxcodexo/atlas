# 01: Walking skeleton: Compose, login, health

**What to build:** A single local command brings up the full stack — PostgreSQL, the study API, the worker, OpenClaw, and 9Router — with migrations applied, a React shell behind a local login, and a system page that shows whether each service is healthy. The first architecture records and glossary are written alongside the skeleton so later tickets build on agreed vocabulary.

**Blocked by:** None (can start immediately).

**Status:** ready-for-agent

- [ ] `docker compose up` starts every service on a clean machine; only loopback ports are published and data services stay on internal networks.
- [ ] PostgreSQL migrations apply cleanly to a fresh volume and are idempotent on rerun.
- [ ] A single local account can log in with an Argon2id password; the session cookie is HttpOnly and SameSite; logout revokes the session; state-changing requests require CSRF; failed logins are rate-limited.
- [ ] The React shell loads only after login and `/system` shows database, API, worker, gateway, and router health with a timestamp.
- [ ] Pytest, httpx, PostgreSQL testcontainers, and one Playwright login smoke test run from the documented commands.
- [ ] The Phase 0 ADRs and `GLOSSARY.md` record the stack, wiki ownership, retrieval, 9Router, MCP scopes, provenance/review, mastery, two-surface UI decisions, and the confirmed course/tutor mapping.
- [ ] Secrets come from a local `.env` and Docker secrets where practical; no secret is committed; the setup notes explain the required file permissions.
