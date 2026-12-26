# 08: OAuth client registration and real-client compatibility

**What to build:** Real hosted and local MCP clients can onboard themselves through standardized OAuth client registration: Client ID Metadata Documents, rate-limited Dynamic Client Registration, and loopback redirect URIs for local CLI agents. Verified against flows modeled on ChatGPT, Claude clients, Claude Code, OpenCode, and Grok.

**Blocked by:** 07 (OAuth refresh tokens, live scope changes, and connection management)

**Status:** ready-for-agent

- [ ] Client ID Metadata Documents are supported: HTTPS client-id URLs are fetched, validated against client metadata (client name, exact redirect URIs, response types, grant types, `none` token auth, PKCE), cached with bounded TTL/size, and rejected for non-HTTPS schemes, private/loopback/link-local/metadata addresses, unsafe redirects, or malformed documents, with SSRF protections covering DNS resolution and redirects.
- [ ] Dynamic Client Registration is advertised in authorization-server metadata and validates redirect URIs, client names, grant/response types, and token auth methods; registration is rate-limited, issues public clients without secrets (or confidential clients with hashed secrets only where supported), audits registration events, and rejects wildcard redirect URIs beyond loopback semantics.
- [ ] Loopback redirect URIs for local clients (`localhost`, `127.0.0.1`, `[::1]`) match with arbitrary ports while non-loopback redirect URIs require exact matches; manually pre-registered clients continue to work.
- [ ] Authorization-server metadata advertises the registration endpoint and CIMD support needed by current clients (PKCE S256, refresh tokens, scopes, supported auth methods) while keeping issuer/resource exact and consistent with protected-resource metadata.
- [ ] End-to-end HTTP/MCP compatibility tests model real client onboarding and execution: ChatGPT web custom connector (discovery, registration, consent, refresh), Claude connectors, Claude Code and OpenCode local loopback clients, Grok header/OAuth clients, and generic bearer-header clients using the same public `/mcp` endpoint.
- [ ] Tests prove SSRF attempts (hostname resolution, redirects, IPv6/IPv4-mapped and metadata targets), invalid registration payloads, and registration floods are rejected or limited with no secret leakage and no weakening of existing auth or read-only projection boundaries.
