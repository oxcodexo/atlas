# 08: OAuth client registration and real-client compatibility

**What to build:** Real hosted and local MCP clients can onboard themselves through standardized OAuth client registration: Client ID Metadata Documents, rate-limited Dynamic Client Registration, and loopback redirect URIs for local CLI agents. Verified against flows modeled on ChatGPT, Claude clients, Claude Code, OpenCode, and Grok.

**Blocked by:** 07 (OAuth refresh tokens, live scope changes, and connection management)

**Status:** done

- [x] Client ID Metadata Documents are supported: HTTPS client-id URLs are fetched, validated against client metadata (client name, exact redirect URIs, response types, grant types, `none` token auth, PKCE), cached with bounded TTL/size, and rejected for non-HTTPS schemes, private/loopback/link-local/metadata addresses, unsafe redirects, or malformed documents, with SSRF protections covering DNS resolution and redirects.
- [x] Dynamic Client Registration is advertised in authorization-server metadata and validates redirect URIs, client names, grant/response types, and token auth methods; registration is rate-limited, issues public clients without secrets (or confidential clients with hashed secrets only where supported), audits registration events, and rejects wildcard redirect URIs beyond loopback semantics.
- [x] Loopback redirect URIs for local clients (`localhost`, `127.0.0.1`, `[::1]`) match with arbitrary ports while non-loopback redirect URIs require exact matches; manually pre-registered clients continue to work.
- [x] Authorization-server metadata advertises the registration endpoint and CIMD support needed by current clients (PKCE S256, refresh tokens, scopes, supported auth methods) while keeping issuer/resource exact and consistent with protected-resource metadata.
- [x] End-to-end HTTP/MCP compatibility tests model real client onboarding and execution: ChatGPT web custom connector (discovery, registration, consent, refresh), Claude connectors, Claude Code and OpenCode local loopback clients, Grok header/OAuth clients, and generic bearer-header clients using the same public `/mcp` endpoint.
- [x] Tests prove SSRF attempts (hostname resolution, redirects, IPv6/IPv4-mapped and metadata targets), invalid registration payloads, and registration floods are rejected or limited with no secret leakage and no weakening of existing auth or read-only projection boundaries.

## Comments

- Implementation commit: `363947b`
- Merge commit: `966fc85`
- Verification: full `pytest` 784 passed; Playwright `friend-keys` and `connect` 6 passed; ruff and mypy passed. The real metadata fetcher accepted the published Claude, Claude Code, and VS Code documents and rejected a wrong-hostname certificate.
- Client compatibility tests model each client's redirect and grant shape. No live ChatGPT, Claude, OpenCode, or Grok client was connected.
- Unsupported grant types are dropped when `authorization_code` is present, because Claude's document lists `jwt-bearer`.
- Dynamically registered clients are not purged.
- Post-merge docs follow-up (`66690dc`): `docs/operations.md` records that dynamically registered clients, expired authorization codes, and expired or revoked tokens are not currently purged.
