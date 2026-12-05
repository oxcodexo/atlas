# 11: Sensitivity boundary

**What to build:** A single, testable boundary that keeps `personal` and `restricted` material on the machine. The student can still store and read that material locally, but it never reaches 9Router, LlamaParse, embeddings, or MCP; the first agent ticket verifies the same rule through chat retrieval.

**Blocked by:** 03 (ADA ingestion and page viewer), 07 (Embeddings and hybrid retrieval), 10 (MCP read surface and scoped tokens).

**Status:** ready-for-agent

- [ ] Sensitivity is enforced at ingestion, conversion, embedding, retrieval, and MCP boundaries.
- [ ] `personal` and `restricted` files are never sent to 9Router chat or embeddings, and never to LlamaParse; the fake router records received content to prove it.
- [ ] MCP and search results omit personal/restricted pages and chunks, while the local study UI still shows them to the owner.
- [ ] An attempt to embed or retrieve restricted content through MCP fails with a structured error.
- [ ] The UI shows sensitivity badges and a clear warning that chat is cloud-bound and must not receive personal data.
- [ ] Tests cover every boundary and the blocked-content audit.
