# 02: Friend API keys in Settings and CLI

**What to build:** The owner can create, inspect, edit, and revoke named read-only friend API keys from the Study app Settings UI and the CLI. Each key covers an explicit subset of courses, has an optional expiry, is stored hashed at rest, and shows its secret exactly once at creation. Key mutations are owner-authenticated, CSRF-protected, and audited.

**Blocked by:** None (can start immediately).

**Status:** done

- [x] Owner management API and CLI commands create, list, update, and revoke friend keys; unauthenticated or non-owner callers are rejected, and unsafe HTTP mutations require CSRF protection.
- [x] Creating a key takes a label, one or more explicit course scopes (with "all courses" expanded to the current six course codes, not future courses), and optional expiry; keys are read-only by construction with no write scopes or write tools.
- [x] New key secrets use a high-entropy opaque format with a recognizable prefix, are returned once at creation, stored only as SHA-256 hashes, never appear in lists/audit/logs, and are independent of existing per-scope owner MCP tokens.
- [x] Key lists show masked metadata (label, explicit course scopes, expiry, created/updated timestamps, last-used timestamp, active/expired/revoked status); edits change label, course scopes, and expiry; revocation takes effect immediately.
- [x] Database migrations add friend-key storage without changing existing owner tokens, sources, wiki, review, quiz, progress, or audit data; create/update/revoke events write audit entries without secrets.
- [x] The Study app Settings UI adds an owner-only API keys section for creating keys, revealing and copying the secret once, viewing the masked list, editing label/courses/expiry, and revoking with clear warnings; existing Settings behavior stays intact.
- [x] CLI supports show-once secret output and machine-readable list/status output; backend, CLI, and Playwright e2e cover lifecycle, auth/CSRF rejection, masking, expiry, edits, revocation, and the Settings flows.

## Comments

- Implementation commit: `ad8da51` (Add friend API key management API, CLI, and Settings UI); branch merge commit: `b877aa4`.
- Merge commit onto `feat/friend-readonly-mcp`: `d35edff`.
- Verification on merged integration tree:
  - pytest: `tests/test_friend_keys.py tests/test_friend_keys_cli.py tests/test_migrations.py tests/test_auth.py tests/test_config.py tests/test_security.py tests/test_mcp.py` — 97 passed, 1 warning.
  - ruff check and ruff format --check on `src tests migrations scripts` — passed.
  - mypy `src` — no issues found in 61 source files.
  - frontend: `npm run build` (locale check, tsc, vite build) and `npm run typecheck` — passed.
  - Playwright e2e: 24 passed (implementer run on ticket branch).
