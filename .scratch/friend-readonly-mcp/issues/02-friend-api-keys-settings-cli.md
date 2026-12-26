# 02: Friend API keys in Settings and CLI

**What to build:** The owner can create, inspect, edit, and revoke named read-only friend API keys from the Study app Settings UI and the CLI. Each key covers an explicit subset of courses, has an optional expiry, is stored hashed at rest, and shows its secret exactly once at creation. Key mutations are owner-authenticated, CSRF-protected, and audited.

**Blocked by:** None (can start immediately).

**Status:** ready-for-agent

- [ ] Owner management API and CLI commands create, list, update, and revoke friend keys; unauthenticated or non-owner callers are rejected, and unsafe HTTP mutations require CSRF protection.
- [ ] Creating a key takes a label, one or more explicit course scopes (with "all courses" expanded to the current six course codes, not future courses), and optional expiry; keys are read-only by construction with no write scopes or write tools.
- [ ] New key secrets use a high-entropy opaque format with a recognizable prefix, are returned once at creation, stored only as SHA-256 hashes, never appear in lists/audit/logs, and are independent of existing per-scope owner MCP tokens.
- [ ] Key lists show masked metadata (label, explicit course scopes, expiry, created/updated timestamps, last-used timestamp, active/expired/revoked status); edits change label, course scopes, and expiry; revocation takes effect immediately.
- [ ] Database migrations add friend-key storage without changing existing owner tokens, sources, wiki, review, quiz, progress, or audit data; create/update/revoke events write audit entries without secrets.
- [ ] The Study app Settings UI adds an owner-only API keys section for creating keys, revealing and copying the secret once, viewing the masked list, editing label/courses/expiry, and revoking with clear warnings; existing Settings behavior stays intact.
- [ ] CLI supports show-once secret output and machine-readable list/status output; backend, CLI, and Playwright e2e cover lifecycle, auth/CSRF rejection, masking, expiry, edits, revocation, and the Settings flows.
