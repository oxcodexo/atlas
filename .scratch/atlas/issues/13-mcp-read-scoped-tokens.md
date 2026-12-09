# 13: MCP read surface and scoped tokens

**What to build:** A standards-based MCP read surface that lets each OpenClaw agent navigate the wiki and search sources through its own token. A token for one course cannot read another course's private material, and personal/restricted content never appears.

**Blocked by:** 04 (UI language and localized diagnostics), 07 (Chunking and full-text source search), 09 (Source pages and evidence), 10 (Embeddings and hybrid retrieval).

**Status:** done

- [x] Streamable HTTP MCP is available at `/mcp/{scope}` for the seven scopes, with missing or invalid tokens rejected.
- [x] Tokens are stored hashed at rest and can be rotated without redeploying the study service.
- [x] `wiki_index`, `wiki_search`, `wiki_get`, `source_search`, `source_get_page`, `wiki_lint`, and `user_profile` are exposed with stable input and output schemas.
- [x] `user_profile` returns the authenticated account's UI language for agent fallback and never exposes credentials, tokens, or other account data.
- [x] A scoped token can read shared indexes and its own course but cannot read another course's private pages or chunks.
- [x] `personal` and `restricted` chunks and pages are excluded from every MCP result.
- [x] Validation, forbidden scope, not found, and internal errors have stable structured shapes.
- [x] MCP contract tests cover the tool list, schemas, auth, scope isolation, and sensitivity filtering.

## Comments

Implemented in `0fdddc7` (`feat(mcp): add scoped read surface and hashed tokens`),
with review fixes in `e50490b` (`fix(mcp): share ranking and harden sensitive filtering`).

- Added Streamable HTTP MCP at `/mcp/{scope}` for `atlas` plus the six course
  scopes, backed by the official MCP SDK and per-scope bearer tokens stored as
  SHA-256 hashes in `mcp_tokens` (migration `0009_mcp_tokens`).
- Added `atlas mcp-token-rotate --scope <scope|all>` and
  `atlas mcp-token-status` so tokens can be provisioned and rotated without a
  study-service redeploy. Plaintext tokens are printed once.
- Exposed the seven read tools with Pydantic input/output schemas, stable
  `{"error": {"code", "message", "details"}}` results, and read-only tool
  annotations.
- Shared retrieval SQL, payloads, and ranking through `atlas.retrieval` so HTTP
  search and MCP apply the same sensitivity filters. `wiki_search`,
  `wiki_get`, `wiki_index`, `source_search`, `source_get_page`, and
  `wiki_lint` exclude `personal`/`restricted` pages, chunks, and evidence.
- Documented MCP setup, token provisioning, and the read-tool list in
  `README.md` and `docs/operations.md`.

Verification:

- `uv run pytest -q` — 204 passed.
- `uv run pytest tests/test_mcp.py -q` — 9 passed (tool list, schemas, auth,
  rotation, all seven scopes, cross-course reads, scope mismatch, personal and
  restricted filtering, source page reads, structured errors, browser-session
  rejection).
- `uv run ruff check src tests migrations` — passed.
- `uv run ruff format --check src tests migrations` — passed.
- `uv run mypy src` — passed.

