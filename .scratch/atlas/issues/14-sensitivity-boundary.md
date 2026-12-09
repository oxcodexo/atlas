# 14: Sensitivity boundary

**What to build:** A single, testable boundary that keeps `personal` and `restricted` material on the machine. The student can still store and read that material locally, but it never reaches 9Router, LlamaParse, embeddings, or MCP; the first agent ticket verifies the same rule through chat retrieval.

**Blocked by:** 03 (ADA ingestion and page viewer), 10 (Embeddings and hybrid retrieval), 13 (MCP read surface and scoped tokens).

**Status:** done

- [x] Sensitivity is enforced at ingestion, conversion, embedding, retrieval, and MCP boundaries.
- [x] `personal` and `restricted` files are never sent to 9Router chat or embeddings, and never to LlamaParse; the fake router records received content to prove it.
- [x] MCP results omit personal/restricted pages and chunks, while the owner's local search and study UI still show them.
- [x] An attempt to embed or retrieve restricted content through MCP fails with a structured error.
- [x] The UI shows sensitivity badges and a clear warning that chat is cloud-bound and must not receive personal data.
- [x] Tests cover every boundary and the blocked-content audit.

## Comments

Implemented in `3521f09` (`feat(sensitivity): enforce one local-only content boundary`)
and hardened in `ef1dd12` (`fix(sensitivity): fail closed and cover review gaps`).

- Added `atlas.sensitivity` as the single policy boundary: `course` content may
  leave the machine, reach agents, be embedded, and be published; `personal` and
  `restricted` content may only be stored, converted locally with Docling, read
  in the study UI, and found through the owner's local full-text search.
- Routed ingestion, LlamaParse fallback, embeddings, wiki publication,
  drafting evidence, review evidence, retrieval, and MCP filtering through the
  policy helper instead of ad-hoc string comparisons.
- MCP now omits sensitive pages and chunks from indexes and searches, and
  explicit `wiki_get`/`source_get_page` attempts return the structured
  `mcp.sensitivity_blocked` error with `boundary`, `sensitivity`, and the
  target id. Direct `index_source` or `index_page` calls on sensitive content
  raise `embedding.sensitivity_blocked`.
- Every blocked MCP read and blocked embedding writes a
  `sensitivity.blocked` row to `audit_log`. Normal local reads are not audited.
- Owner `/api/search` and `/api/search/sources` keep sensitive sources in the
  full-text side while vector retrieval and MCP remain course-only.
- The UI shows sensitivity badges in the source list, viewer, and search
  results; the viewer warns on local-only sources; the dashboard warns that
  chat is cloud-bound and must never receive personal or restricted material.
  English and French catalogs were updated.
- Updated `README.md`, `docs/operations.md`, ADR-0005, and the product spec to
  describe owner-local search and the structured sensitivity denials.
- Review hardening: unknown sensitivity values now fail closed; LlamaParse
  requires an explicit sensitivity argument; direct wiki-page embedding is
  guarded and audited; and tests now prove owner source search keeps sensitive
  items, drafting sends no sensitive evidence to cloud chat, and sensitive wiki
  pages cannot be embedded.

Verification:

- `uv run pytest -q` — 216 passed.
- `uv run ruff check src tests` — passed.
- `uv run ruff format --check src tests migrations` — passed.
- `uv run mypy src/atlas` — passed.
- `npm --prefix frontend run build` — passed (locale parity, TypeScript, Vite).
- `npm --prefix frontend run e2e -- e2e/sensitivity.spec.ts` — 1 passed
  (badges, upload warning, viewer warning, dashboard chat warning).
- Boundary coverage: fake 9Router recorded no embedding or chat input for
  sensitive ingestion, LlamaParse received no requests, the audit tables were
  checked for both blocked embeddings and blocked MCP reads, and MCP search was
  verified to omit personal/restricted sources.
