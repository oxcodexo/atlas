# 07: OAuth refresh tokens, live scope changes, and connection management

**What to build:** OAuth connections stay usable across access-token expiry via rotating refresh tokens, remain subject to live key-scope and revocation changes, and can be inspected and selectively revoked by the owner from the CLI and Study app Settings.

**Blocked by:** 06 (OAuth 2.1 authorization server with API-key consent)

**Status:** done

- [x] Token exchange issues opaque hashed refresh tokens lasting 30 days; refresh rotates the refresh token on every use, issues a new short-lived access token, detects copied-token reuse, invalidates the affected connection/token family, and audits reuse detection.
- [x] Narrowing a friend key's course scopes takes effect immediately on all existing access and refresh tokens; widening scopes does not expand existing tokens and requires the friend to authorize again, preserving the previously authorized course snapshot.
- [x] Expiring or revoking a friend key invalidates all associated access tokens, refresh tokens, and connections immediately; revoking one OAuth connection invalidates only that connection's tokens while other connections for the key and direct key use continue.
- [x] Owner management API and CLI list connections per key with client identity, created and last-used times, authorized courses, and status, and can revoke one connection; token/code/secret values never appear in responses, UI, or audit details.
- [x] Study app Settings expands each key to show active OAuth connections with per-connection revoke and current key status/last-used time, alongside warnings that revoking a key ends all connections and widening scopes requires reauthorization.
- [x] Key creation/update/revocation, OAuth authorization/denial, token exchange, refresh rotation, reuse detection, and connection revocation are all audited with key label and client identity where applicable and no secret plaintext.
- [x] Backend/CLI tests and Playwright e2e cover refresh rotation and reuse, live narrowing, widening reauthorization, key and connection revocation isolation, connection listing, and Settings connection-revoke flows.

## Comments

- Implementation commit: `cddd050`
- Merge commit: `10cf6eb`
- Verification: full `pytest` 710 passed with 1 setup error caused by running with `-p no:logging` (no `caplog`); that file and the added CLI test then passed normally. Playwright `friend-keys` and `connect` specs 6 passed; ruff, mypy, and frontend typecheck passed.
- Tests ran against a local Postgres 17 + pgvector (no Docker in the sandbox). Not tried through Caddy or with a live hosted client.
- Extending an expired key revives its unexpired tokens.
- Post-merge docs follow-up (`66690dc`): `docs/operations.md` now says extending an expired key does not revive its old tokens or connections. Frontend expiry-warning copy still says an extended key becomes active again and needs a coordinated update.
