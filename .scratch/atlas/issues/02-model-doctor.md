# 02: Model doctor

**What to build:** A doctor that proves the configured 9Router can actually support ATLAS: chat, tool calling, JSON output, embeddings, and a usable embedding dimension. It runs from the CLI and from the system page, records the chosen models and dimension, and explains failures instead of silently falling back.

**Blocked by:** 01 (Walking skeleton: Compose, login, health).

**Status:** ready-for-agent

- [ ] The doctor runs a chat completion, a tool call, a strict JSON response, an embedding request, and a dimension check against 9Router.
- [ ] Each check reports pass or fail with an actionable French message, the model used, latency, and the observed dimension.
- [ ] A successful run records the chat model, embedding model, and embedding dimension in the system configuration/status.
- [ ] Authentication failure, unreachable router, missing tool support, invalid JSON, and dimension mismatch are distinct, visible failures; no fallback endpoint is attempted.
- [ ] `/system` shows the last doctor run, its timestamp, per-check results, and the pinned dimension.
- [ ] Tests cover every pass/fail path with a fake 9Router and require no real provider.
- [ ] The README or operations notes explain when to run the doctor and how to interpret a failure.
