# 13: MCP read surface and scoped tokens

**What to build:** A standards-based MCP read surface that lets each OpenClaw agent navigate the wiki and search sources through its own token. A token for one course cannot read another course's private material, and personal/restricted content never appears.

**Blocked by:** 04 (UI language and localized diagnostics), 07 (Chunking and full-text source search), 09 (Source pages and evidence), 10 (Embeddings and hybrid retrieval).

**Status:** ready-for-agent

- [ ] Streamable HTTP MCP is available at `/mcp/{scope}` for the seven scopes, with missing or invalid tokens rejected.
- [ ] Tokens are stored hashed at rest and can be rotated without redeploying the study service.
- [ ] `wiki_index`, `wiki_search`, `wiki_get`, `source_search`, `source_get_page`, `wiki_lint`, and `user_profile` are exposed with stable input and output schemas.
- [ ] `user_profile` returns the authenticated account's UI language for agent fallback and never exposes credentials, tokens, or other account data.
- [ ] A scoped token can read shared indexes and its own course but cannot read another course's private pages or chunks.
- [ ] `personal` and `restricted` chunks and pages are excluded from every MCP result.
- [ ] Validation, forbidden scope, not found, and internal errors have stable structured shapes.
- [ ] MCP contract tests cover the tool list, schemas, auth, scope isolation, and sensitivity filtering.
