# 04: Public read-only friend MCP endpoint with direct bearer keys

**What to build:** Friends can call a public Streamable HTTP MCP endpoint at `https://mcp.<base>/mcp` with a friend API key bearer token and get read-only access to approved course knowledge in their granted courses. The endpoint advertises only five content read tools, works with current and legacy MCP clients, and refuses every write tool and every piece of hidden or personal data.

**Blocked by:** 02 (Friend API keys in Settings and CLI), 03 (VPS public ingress with DuckDNS and Caddy, Tailscale removed)

**Status:** done

- [x] Public `/mcp` accepts `Authorization: Bearer <friend-key>` only; missing/invalid/expired/revoked keys, query-string tokens, and non-Bearer schemes return 401 with `WWW-Authenticate: Bearer resource_metadata="https://mcp.<base>/.well-known/oauth-protected-resource/mcp"` and reveal no key details.
- [x] The endpoint supports MCP protocol `2026-07-28` discovery/stateless requests and the legacy initialize handshake over Streamable HTTP, preserving structured content, typed schemas, and protocol metadata for both; server instructions describe course knowledge, the five tools, approved-only read-only scope, citation expectations, and where to find help, with no secrets.
- [x] Tool list and call dispatch contain exactly `wiki_index`, `wiki_search`, `wiki_get`, `source_search`, and `source_get_page`, each with title, output schema, contract-style description, and read-only/non-destructive/idempotent annotations; calls to every other tool name (write, review, quiz, progress, mastery, profile, lint, sandbox, or unknown) are rejected server-side.
- [x] Friend visibility projects approved wiki pages of types concept/source/synthesis/report in granted courses only (no drafts, notes, deprecated, or withdrawn pages) and non-trashed `course`-sensitivity sources in granted courses only; personal/restricted material and existing sensitivity blocks remain enforced.
- [x] Course scoping is enforced across all five tools: index/search results and counts include only granted courses; an explicit course filter outside the grant returns a forbidden-scope error; direct page or source IDs outside the grant or outside visibility return not found without metadata leaks; link maps and evidence lists omit hidden, sensitive, and out-of-scope references; citations use the configured public Study app origin; result caps and truncation remain bounded.
- [x] Friend key last-used timestamps update on successful authentication; existing internal `/mcp/{scope}` endpoints, owner tokens, write tools, scope guards, and tutor behavior remain unchanged and unreachable publicly.
- [x] HTTP/MCP contract tests cover auth failures, both protocol modes, exact tool surface/annotations, approved/no-notes projection, course isolation, source and sensitivity filtering, filtered links/evidence, public citation URLs, hidden-tool rejection, last-used updates, and unchanged internal MCP behavior.

## Comments

- Implementation commit: `f21f8c2` (ticket/04-public-friend-mcp-direct-keys)
- Merge commit: `9e4e779` (`Merge ticket/04-public-friend-mcp-direct-keys` into `feat/friend-readonly-mcp`)
- Verification on integration worktree:
  - `UV_NO_SYNC=1 PYTHONPATH="$PWD/src" .venv/bin/pytest tests/test_friend_mcp.py tests/test_mcp.py tests/test_mcp_write.py tests/test_mcp_quiz_modes.py tests/test_mcp_quiz_progress.py tests/test_mcp_sandbox.py tests/test_friend_keys.py tests/test_config.py tests/test_deployment_contracts.py tests/test_security.py -q` → 175 passed, 1 warning
  - `.venv/bin/ruff check src tests migrations scripts && .venv/bin/ruff format --check src tests migrations scripts` → all checks passed, 145 files formatted
  - `.venv/bin/mypy src` → success, no issues in 62 source files
  - `static_dir`/frontend not touched by the merge, so frontend build/typecheck not run.
