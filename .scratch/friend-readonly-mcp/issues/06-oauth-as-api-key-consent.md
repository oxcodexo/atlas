# 06: OAuth 2.1 authorization server with API-key consent

**What to build:** A built-in OAuth 2.1 authorization server on `auth.<base>` lets a friend connect a pre-registered MCP client to the public read-only endpoint by pasting their friend API key once on a consent page. Clients discover the flow from the MCP 401 challenge and metadata, authorize with PKCE S256, show the key's granted courses, exchange a single-use code for a hashed one-hour access token, and use that token on `/mcp`.

**Blocked by:** 04 (Public read-only friend MCP endpoint with direct bearer keys)

**Status:** done

- [x] Protected-resource metadata at `https://mcp.<base>/.well-known/oauth-protected-resource/mcp` advertises the exact resource `https://mcp.<base>/mcp` and authorization server `https://auth.<base>`; the `/mcp` 401 `WWW-Authenticate` header points at it, with no cross-host redirects on MCP requests.
- [x] Authorization-server metadata at `https://auth.<base>/.well-known/oauth-authorization-server` (plus OIDC discovery compatibility at `/.well-known/openid-configuration`) advertises the issuer, authorization/consent and token endpoints, supported PKCE S256 and client auth methods, and course scopes, advertising only endpoints that exist.
- [x] Pre-registered OAuth clients can be created/configured with exact redirect URIs and client auth settings; authorization requests validate client, exact redirect URI, response type, `code_challenge` with S256 only (missing or plain rejected), and any supplied `resource` indicator against the MCP resource; authorization errors never redirect to unvalidated redirect URIs.
- [x] The consent page on `auth.<base>` asks for a friend API key, rejects invalid/expired/revoked keys with a clear non-redirecting error, displays the key label and effective granted courses, offers approve/deny, is CSRF-protected and rate-limited, and redirects only to the validated redirect URI with code, state, and `iss` (or `access_denied` on denial).
- [x] Authorization codes are opaque, single-use, short-lived, and bound to client, redirect URI, resource, PKCE challenge, friend key, and authorized course snapshot; token exchange validates code, client, redirect URI, verifier, and resource, issues an opaque hashed approximately one-hour access token, and records a connection/grant tied to the key, client, and course snapshot; query-string or non-Bearer token presentation is rejected.
- [x] `/mcp` accepts valid OAuth access tokens alongside direct friend keys with the same read-only friend projection; key expiry/revocation and connection revocation invalidate access tokens immediately; OAuth calls carry key label and OAuth client identity in audit records without storing token/code plaintext or secrets.
- [x] HTTP/MCP tests cover metadata and 401 challenge discovery, PKCE S256 enforcement, redirect/resource/`iss` checks, consent key outcomes and course display, CSRF/rate-limit protections, single-use codes, token exchange, `/mcp` acceptance, revocation/expiry invalidation, and audit without secret leakage.

## Comments

- Implementation commit: `5b8f0fe`
- Merge commit: `85994f6`
- Verification: full `pytest` had 699 passed and 4 failures on the hardcoded migration head; after updating those assertions, health, migration, and OAuth tests passed (33). Playwright 76 passed; ruff and mypy passed.
- A one-off (uncommitted) Chromium check ran key entry, approval, and the redirect back with code/state/iss over loopback. Not tried through Caddy or with a live hosted client.
- Register clients with `atlas oauth-client-create --name NAME --redirect-uri URL [--confidential]`.
- Consent rate limiting is in-process and resets on restart. Expired codes and tokens are not purged.
