# ADR-0004: 9Router as the sole model and embedding gateway

- Status: Accepted; confirmed 2026-12-27 by ADR-0018; dashboard exposure amended 2027-01-02 by ADR-0020 (public `https://9router.<base>` dashboard host; internal OpenAI API remains container/loopback-only and public model API paths return 404)
- Date: 2026-12-05

## Context

The student needs chat, tool calling, structured JSON, and embeddings across
providers, including subscription OAuth and free tiers. Provider APIs, keys, and
failure modes differ. If each part of ATLAS called providers directly, secrets
would spread across services, fallback behavior would be implicit, and changing
a model would mean touching agent and application code.

## Decision

9Router at `http://127.0.0.1:20128` is the only path to chat and embedding
models. OpenClaw and the study service call its OpenAI-compatible API. Provider
credentials live in 9Router, not in application code or agent prompts.

Rules:

- The dashboard is loopback-only at `http://127.0.0.1:20128`. No public model
  endpoint is exposed; ADR-0018's Caddy edge has no 9Router hostname, so
  administration uses an SSH tunnel.
- Provider access uses configured API keys or supported OAuth; there is no
  credential scraping, cookie extraction, or provider browser automation.
- There is no second router and no silent fallback endpoint. A provider failure
  surfaces as a clear error, a saved draft, and a retry action.
- The model doctor verifies chat, tool calling, JSON output, embeddings, and
  embedding dimension before ingestion is enabled.
- Chat model, per-agent model assignments, embedding model, and dimension are
  configuration, not code.
- Logs redact provider keys and tokens. Usage records model, tokens, latency, and
  estimated cost where available.
- `course` content may be sent to providers. `personal` and `restricted` content
  is never sent to 9Router, including for embeddings.

## Consequences

- One place to configure providers, rotate keys, and inspect usage.
- Model changes are configuration plus a doctor run, not a code change.
- 9Router becomes a single point of failure. That is accepted and made visible:
  the stack fails clearly instead of silently degrading to another provider.
- Tool-calling, JSON reliability, and embedding availability are the largest
  technical risks; the doctor, schema validation, bounded retries, and
  full-text fallback mitigate them.
- Subscription OAuth carries account and terms-of-service risk. It stays local
  and is reviewed before being enabled by default.

## Alternatives considered

- **Direct provider SDKs in the study service:** rejected; spreads credentials
  and duplicates retry/usage logic.
- **LiteLLM or a custom proxy:** rejected; 9Router already provides the
  dashboard, routing, and provider coverage the student needs.
- **Local inference:** out of scope. The host is 16 GB and the student chose
  cloud models for course content.

## Amendments

- 2027-01-02: ADR-0020 adds the exact public `https://9router.<base>` Caddy
  dashboard host for provider/model/combo/API-key administration. The earlier
  loopback-only dashboard/hostname statements above are superseded for that
  dashboard host only. The internal OpenAI-compatible API remains
  Compose/loopback-only (`http://router:20128/v1`, `127.0.0.1:20128`), and all
  public model API paths are blocked with 404 at Caddy.
