# Shared read-only MCP for friends

Status: ready-for-agent
Feature: friend-readonly-mcp
Date: 2026-12-26

## Problem Statement

The student's ATLAS stack holds course sources, an approved wiki, and personal
study state. Friends want to use the course knowledge from their own agents
(ChatGPT, Claude, Grok, OpenCode, and other MCP clients), but today the MCP
surface is only for the student's own agents: it is local-only, uses one static
bearer token per scope, has no way to issue a scoped key to another person, and
exposes write tools and personal study data alongside course content.

The student wants to run the stack on a VPS and share courses read-only with
friends. Friends should never be able to modify the wiki, ingest sources, or
see the student's personal study state. Only the student may ingest material,
manage the library, or reach internal owner tooling. Hosted agents such as
ChatGPT and Claude connect from vendor infrastructure over public HTTPS and
usually require OAuth, so static bearer tokens alone are insufficient. The
student also does not want to buy a domain, yet needs a stable HTTPS hostname
for OAuth metadata and redirects. Finally, friends need clear instructions and
a copyable prompt so their agents use the MCP tools correctly, and the student
needs a way to create, scope, inspect, and revoke friend credentials.

## Solution

Add a separate public, read-only friend MCP endpoint at one stable URL,
`https://mcp.<base>.duckdns.org/mcp`, backed by named friend API keys with
explicit course scopes and a built-in OAuth 2.1 authorization server on
`https://auth.<base>.duckdns.org`. A friend can either send their API key as a
bearer token (where the client supports headers) or authorize a client such as
ChatGPT or Claude through OAuth by pasting their API key on a consent page once.
API keys and OAuth credentials are owner-managed in the Study app Settings UI
and via the CLI, stored hashed, and revocable immediately.

The external endpoint exposes only the five course-content read tools and
projects the course corpus as seen by friends: approved wiki pages of types
concept, source, synthesis, and report (never notes or drafts), and non-trashed
course-sensitivity sources, scoped to the friend's granted courses. All writes,
personal study data, assessment tools, and internal owner MCP endpoints remain
private.

The student runs the stack on a VPS with a free DuckDNS base name and a Caddy
edge proxy in Compose. Public HTTPS hosts are `study.<base>`, `mcp.<base>`,
`auth.<base>`, `ctrl.<base>`, and `sandbox.<base>`; the Study app stays behind
the owner password login (with its existing rate limits and CSRF protection),
the Control UI is protected by the gateway token and edge rate limits, the
widget sandbox remains on its dedicated unauthenticated origin, and 9Router
stays loopback-only. Tailscale Serve is removed.

The server publishes concise instructions, an MCP prompt template, a copyable
prompt in the owner UI, and a public `/connect` page explaining how to connect
each supported client. Per-key rate limits and audit logging cover all external
MCP use.

## User Stories

**Sharing boundary and friend keys**

1. As the student, I want to create a named friend key for one friend or agent,
   so that I can share specific courses without giving away my own login or
   internal agent tokens.
2. As the student, I want each friend key to carry only course scopes I choose
   from the six courses, so that a friend sees only the material I granted.
3. As the student, I want keys created as read-only by construction, so that no
   friend credential can ever call a write tool, ingest a source, or change
   settings.
4. As the student, I want to grant all current courses explicitly as a snapshot,
   so that a course I ingest later is not automatically visible to existing
   friends.
5. As the student, I want an optional expiry date on a key, so that temporary
   access ends without manual cleanup.
6. As the student, I want to see a key's secret only once at creation, so that
   stored credentials cannot be recovered from the app or database later.
7. As the student, I want keys stored as hashes at rest, so that a database leak
   does not reveal usable friend credentials.
8. As the student, I want to edit a key's label, course scopes, or expiry, so
   that I can narrow or adjust access without recreating the key and losing its
   audit trail.
9. As the student, I want narrowing a key's course scopes to take effect
   immediately on existing OAuth tokens, so that revoking a course is prompt.
10. As the student, I want widening a key's course scopes to require the friend
    to authorize again, so that access never silently expands without consent.
11. As the student, I want to revoke a key instantly, so that a leaked key or
    OAuth token stops working on the next request.
12. As the student, I want expiry to behave like revocation, so that expired
    keys and their OAuth tokens fail closed.
13. As the student, I want to see a masked list of my keys with label, course
    scopes, expiry, created date, last-used timestamp, and status, so that I can
    audit who has access.
14. As the student, I want to see active OAuth connections for each key with
    client name, creation date, and last-used time, so that I can tell which
    agents are connected.
15. As the student, I want to revoke one OAuth connection without breaking the
    friend's other clients, so that I can cut off one device or app selectively.
16. As the student, I want the same key and connection management from both the
    Study app Settings UI and the CLI, so that I can manage access even when I
    cannot open the browser.

**Friend onboarding and client compatibility**

17. As a friend, I want to receive a single MCP URL and an API key from the
    student, so that I can connect without creating an ATLAS account.
18. As a friend using Claude or another header-capable client, I want to paste
    the API key as an `Authorization: Bearer` header, so that I can connect
    without an OAuth flow.
19. As a friend using Claude Code, I want the server URL and bearer header to
    work through standard MCP client configuration, so that I can use ATLAS
    from my coding agent.
20. As a friend using OpenCode, I want remote Streamable HTTP MCP with my
    bearer header to work, so that I can add ATLAS to my global OpenCode config.
21. As a friend using Grok clients that accept headers, I want the same bearer
    header or OAuth flow to work, so that I can use my own Grok agent.
22. As a friend using ChatGPT web, I want to add the MCP URL as a custom
    connector and authorize through OAuth by pasting my API key once, so that I
    do not need a password or account on the student's server.
23. As a friend, I want the OAuth consent page to show which courses my key
    grants before I approve, so that I understand what the client will access.
24. As a friend, I want to re-paste my API key when authorizing another client,
    so that each agent gets its own revocable connection.
25. As a friend, I want invalid, expired, or revoked keys to be rejected at
    consent time with a clear error, so that I know to ask the student for a new
    key.
26. As a friend, I want my agents to keep working across token refreshes
    without repeated logins, so that long study sessions are not interrupted.
27. As a friend, I want the connection steps and a copyable prompt explained on
    a public help page, so that I can set up each client myself.

**OAuth 2.1 authorization server**

28. As a ChatGPT connector, I want OAuth discovery through protected-resource
    metadata and authorization-server metadata, so that I can start the flow
    from the MCP URL alone.
29. As an MCP client, I want a 401 response with a `WWW-Authenticate` header
    pointing to the protected-resource metadata when I send no valid token, so
    that I can discover how to authorize.
30. As an OAuth client, I want the protected-resource metadata to advertise the
    exact MCP resource and the authorization server, so that audience binding
    is unambiguous.
31. As an OAuth client, I want authorization code flow with PKCE S256 only, so
    that public clients cannot downgrade to weaker flows.
32. As an OAuth client, I want to register through Client ID Metadata Documents,
    Dynamic Client Registration, or a manually pre-registered client, so that
    current ChatGPT, Claude, Claude Code, OpenCode, and Grok clients can connect.
33. As an OAuth client, I want the authorization response to include the `iss`
    parameter so that issuer mix-up attacks are mitigated.
34. As an OAuth client, I want `resource` indicators accepted and checked at
    authorization and token exchange, so that tokens issued for ATLAS cannot be
    reused against another resource.
35. As an OAuth client, I want exact redirect-URI validation, including support
    for loopback redirects with arbitrary ports for local clients, so that codes
    cannot be sent to another destination.
36. As an OAuth client, I want individual connections revocable, so that a user
    or owner can cut off one client without affecting others.
37. As the student, I want CIMD metadata URLs fetched safely with SSRF
    protections and caching, so that the server cannot be made to probe internal
    addresses.
38. As the student, I want Dynamic Client Registration rate-limited and
    validated, so that anonymous clients cannot flood the server with
    registrations.
39. As the student, I want access tokens short-lived and refresh tokens rotated
    with reuse detection, so that stolen refresh tokens are detectable and
    contained.
40. As the student, I want any key revocation, key expiry, or connection
    revocation to immediately kill associated access and refresh tokens, so that
    access ends promptly.
41. As the student, I want OAuth tokens bound to the same key label, course
    scopes, and audit identity as the friend key, so that every call is
    attributable.
42. As the student, I want tokens opaque and hashed at rest, so that database
    access does not expose usable bearer tokens.
43. As the student, I want authorization errors never redirected to unvalidated
    redirect URIs, so that the authorization endpoint cannot be used as an open
    redirector.
44. As the student, I want the consent form to be CSRF-protected and
    rate-limited, so that the API-key submission page cannot be abused.
45. As the student, I want a pre-registered confidential client option for
    first-party or trusted test clients, so that I can integrate without exposing
    a client secret when not needed.
46. As a friend, I want the authorization page to work in a normal browser over
    trusted HTTPS without interstitials, so that ChatGPT and Claude OAuth flows
    complete cleanly.
47. As the student, I want OAuth clients' access tokens accepted only in the
    `Authorization` bearer header, never in URLs, so that tokens do not leak in
    logs or history.

**Read-only content contract**

48. As a friend, I want the MCP server to advertise only five tools:
    `wiki_index`, `wiki_search`, `wiki_get`, `source_search`, and
    `source_get_page`, so that neither I nor my agent can invoke writes or read
    personal study data.
49. As a friend's agent, I want every advertised tool marked with a read-only
    annotation, non-destructive annotation, title, and clear contract
    description, so that clients treat calls as reads and present them clearly.
50. As a friend, I want wiki listing, search, and reading limited to approved
    pages of types concept, source, synthesis, and report, so that drafts,
    student notes, deprecated pages, and withdrawn pages stay private.
51. As a friend, I want source search and page reads limited to non-trashed
    sources with course sensitivity, so that personal and restricted material
    never crosses the boundary.
52. As a friend, I want course-scoped searches and index responses to include
    only my granted courses, so that I cannot enumerate courses I was not
    granted.
53. As a friend, I want a request naming a course outside my grant to be
    rejected clearly, and a direct page or source ID outside my grant to appear
    not found, so that the boundary is enforced consistently without leaking
    titles or content.
54. As a friend, I want wiki link maps and evidence lists filtered to
    visible content, so that a visible page cannot reveal hidden pages or
    sensitive sources through references.
55. As a friend, I want citations on wiki pages and source pages to point at
    the public Study app origin, so that links open properly for me.
56. As a friend, I want search results to respect the existing result caps and
    truncation behavior, so that responses stay bounded.
57. As the student, I want the external endpoint to reject calls to any tool not
    in the friend allowlist even if a client guesses its name, so that tool
    hiding is not the security boundary.
58. As the student, I want the existing internal owner MCP endpoints for
    per-scope tokens unchanged, including their write tools and scope rules, so
    that OpenClaw tutors keep working as before.
59. As the student, I want the writable internal MCP endpoints unreachable from
    public ingress, so that only the Docker network can call them.
60. As the student, I want the friend endpoint to support current MCP
    protocol discovery as well as the legacy initialize handshake, so that
    both latest and lagging clients connect reliably.
61. As a friend's agent, I want well-typed output schemas and structured
    content preserved on the five read tools, so that clients can rely on
    stable fields.
62. As the student, I want sensitivity and scope denials audited just like
    successful tool calls, so that blocked attempts are visible in the audit
    trail.

**Usage prompt and connection guidance**

63. As a friend's agent, I want the MCP server to send concise server
    instructions during connection setup, so that I know to use the read tools
    for course questions and cite evidence.
64. As a friend's agent, I want an MCP prompt template named `atlas_usage`, so
    that I can load detailed ATLAS usage guidance on demand.
65. As a friend, I want a copyable prompt in the owner UI block and on the
    `/connect` page, so that I can paste guidance into clients that ignore
    server instructions.
66. As a friend, I want `/connect` to list setup steps for ChatGPT, Claude,
    Claude Code, OpenCode, Grok, and generic header clients, so that I can
    connect without asking the student for technical steps.
67. As a friend, I want `/connect` to be readable without logging in and to
    contain no secrets, so that I can share or bookmark it safely.
68. As the student, I want the copyable prompt to mention the tool names,
    approved-content scope, read-only behavior, and citation expectations, so
    that agents do not guess unsupported tools or claim access to notes or
    quizzes.

**Abuse controls, audit, and safety**

69. As the student, I want a configurable per-key rate limit shared by all of a
    key's OAuth tokens, so that one credential cannot hammer the VPS or evade
    limits by creating more connections.
70. As an agent hitting the limit, I want a 429 response with `Retry-After`, so
    that my client can back off cleanly.
71. As the student, I want every external MCP call audited with key label,
    OAuth client identity when present, tool name, status, and error code, so
    that I can reconstruct who called what.
72. As the student, I want key creation, updates, revocation, OAuth
    authorization, consent denial, token issuance, refresh reuse detection, and
    connection revocation audited, so that access changes have provenance.
73. As the student, I want failed bearer authentication and forbidden-scope
    attempts to reveal no tokens, keys, or hidden content in responses or logs,
    so that errors do not leak secrets.
74. As the student, I want API key and OAuth token values never logged in
    plaintext and never stored in audit details, so that logs are safe to share.
75. As the student, I want the public health/docs surface minimized and
    interactive API documentation disabled on the public deployment, so that
    internal schema details are not advertised.
76. As the student, I want the Study app public login to keep its existing
    password-only authentication, Argon2id hashing, login rate limiting called
    with the real client IP, CSRF protection, and secure cookies over HTTPS, so
    that public admin access has the controls I chose.
77. As the student, I want no registration or friend login into the Study app,
    so that friends only interact through the read-only MCP endpoint.
78. As the student, I want the Control UI behind a strong gateway token and
    edge rate limits, so that public access to my write-capable agents is not
    trivially brute-forceable.

**VPS deployment and public surfaces**

79. As the student, I want to run the stack on a VPS with a free DuckDNS base
    name and public HTTPS on port 443 without buying a domain, so that friends'
    hosted agents can reach the MCP server from vendor infrastructure.
80. As the student, I want Caddy in Compose to obtain and renew per-host
    Let's Encrypt certificates for the public hostnames, so that TLS is trusted
    with no manual certificate steps.
81. As the student, I want only exact public hosts and paths exposed:
    Study app UI/API and `/connect` on `study.<base>`, `/mcp` and protected
    resource metadata on `mcp.<base>`, OAuth endpoints and metadata on
    `auth.<base>`, Control UI on `ctrl.<base>`, and the widget sandbox on
    `sandbox.<base>`, so that everything else returns 404 at the edge.
82. As the student, I want internal owner MCP paths blocked at the proxy on the
    Study app host and reachable only inside the Compose network, so that
    write-capable tokens never traverse the public proxy.
83. As the student, I want 9Router to remain loopback-only with no public
    hostname, so that its dashboard and provider credentials stay private.
84. As the student, I want the widget sandbox to remain on its own distinct
    public origin and serve only widget assets/iframes, so that Control UI
    widgets work without collapsing origins.
85. As the student, I want the frontend's Open ATLAS link to use configured
    public origins instead of hardcoded Tailscale port 8443 logic, so that
    Control UI links work on the VPS.
86. As the student, I want all Tailscale Serve scripts, Tailscale-named origin
    settings, tests, and docs removed, so that the VPS deployment has one clear
    topology.
87. As the student, I want `/mcp` and OAuth hosts to be separate origins from
    the Study app and Control UI, so that cookies and redirects stay isolated.
88. As the student, I want the reverse proxy to preserve the public host and
    set trusted forwarded proto/client IP headers, so that cookies, CSRF origin
    checks, citations, and login lockouts use the real public values.
89. As the student, I want the Study app and Control UI to derive their allowed
    origins from configured public origins, so that CSRF/origin checks and WebApp
    links work on `study.<base>` and `ctrl.<base>`.
90. As the student, I want clear operations documentation for creating a
    DuckDNS record, opening VPS ports 80/443, starting Caddy, and reaching
    9Router over an SSH tunnel, so that deployment is reproducible.

**Admin UI and lifecycle**

91. As the student, I want an API keys section in Study app Settings listing
    keys and active OAuth connections, so that I can manage sharing without a
    terminal.
92. As the student, I want the create-key flow to let me pick label, courses,
    and optional expiry, then show the secret once with copy controls and a
    copyable connection/prompt block, so that I can send everything a friend
    needs.
93. As the student, I want Settings to warn that widening scopes requires
    reauthorization and that revoking a key kills its connections, so that I
    understand the effect before confirming.
94. As the student, I want CLI commands for creating, listing, updating,
    revoking, and inspecting keys and connections, with JSON output and
    show-once secrets, so that I can automate and script access management.
95. As the student, I want database migrations to add sharing state without
    changing existing owner tokens, sources, wiki data, review data, or study
    history, so that upgrades are safe.
96. As the student, I want existing internal agents and tests to keep passing
    after the sharing layer is added, so that my daily study workflow is not
    disrupted.

## Implementation Decisions

### Friend API keys and owner management

- Introduce a separate **friend API key** credential type alongside existing
  per-scope MCP tokens. Existing owner MCP tokens stay unchanged and internal.
- A friend key has an identifier, label, optional note/description if provided
  by UI/CLI, a set of explicit course scopes, optional expiry timestamp,
  creation/update timestamps, last-used timestamp, and revocation state. The
  default creation flow requires at least one course; "all courses" expands to
  the six explicit course codes at creation or edit time.
- Secrets are high-entropy opaque bearer values with an identifiable prefix for
  diagnostics, shown once on creation and stored only as SHA-256 hashes.
  Lookups are constant-time/token-hash based like existing tokens. Lists and
  audit records never show the secret.
- Owner management API contracts (session-authenticated; unsafe methods also
  CSRF-protected):
  - list friend keys with masked metadata and connection summaries,
  - create a key and return the secret once,
  - update label, explicit course scopes, and expiry,
  - revoke a key immediately,
  - list OAuth connections for a key,
  - revoke one OAuth connection.
- CLI mirrors create/list/update/revoke and connection list/revoke with
  show-once secrets and machine-readable output where practical.
- Scope updates are evaluated live against the key: narrowing intersects with
  existing token grants immediately; widening does not retroactively expand
  existing OAuth tokens (they keep their authorized course snapshot and must be
  reauthorized for newly granted courses).
- Revocation or expiry of a key invalidates direct key use and all OAuth
  tokens/refresh tokens for that key on the next request.

### Public friend MCP endpoint

- Add a separate public endpoint at `https://mcp.<base>.duckdns.org/mcp` that
  accepts either a valid friend API key or a valid OAuth access token as an
  `Authorization: Bearer` credential. It is separate from the existing internal
  per-scope MCP endpoints, which remain unchanged and non-public.
- Support MCP `2026-07-28` discovery and stateless request behavior alongside
  the legacy initialize-based handshake currently used by lagging clients.
  Return required protocol metadata, use the current Streamable HTTP response
  format, and publish tool annotations, output schemas, and server
  instructions.
- Advertise exactly five tools on the friend endpoint: `wiki_index`,
  `wiki_search`, `wiki_get`, `source_search`, and `source_get_page`. All are
  read-only, non-destructive, idempotent, closed-world tools with titles and
  contract-style descriptions. `wiki_lint`, `user_profile`, review, quiz,
  progress, mastery, sandbox, and all write tools are absent and also rejected
  server-side by name.
- Create a friend read projection/context derived from the authenticated
  credential (key identity, OAuth client identity if any, authorized course set,
  label). Every tool implementation enforces this projection; it is not just a
  tool-list filter:
  - `wiki_index`: include only granted courses and only approved
    concept/source/synthesis/report pages with counts reflecting that view.
  - `wiki_search`: search only approved concept/source/synthesis/report pages
    in granted courses; do not expose a status override that can request drafts;
    force approved visibility and exclude notes and local-only pages.
  - `wiki_get`: only approved non-note visible pages in granted courses; strip
    links and evidence pointing to hidden/sensitive/out-of-scope content.
  - `source_search`: only non-trashed course-sensitivity sources in granted
    courses.
  - `source_get_page`: only pages of non-trashed course-sensitivity sources in
    granted courses; otherwise return not found or the appropriate forbidden
    scope error without leaking metadata.
  - Explicit `course` filter parameters outside the grant return a forbidden
    scope error; direct IDs outside the grant return not found. Existing
    sensitivity blocking remains the outer boundary and is now paired with the
    approved/no-notes filter.
  - Citations use the public Study app origin (`ATLAS_PUBLIC_BASE_URL`) so links
    resolve for friends.
- Preserve existing tool input restrictions (limits, strict validation) and
  output caps. Use existing structured content output conventions.

### Built-in OAuth 2.1 authorization server

- Host the authorization server at `https://auth.<base>.duckdns.org` as a
  dedicated pathless origin; MCP resource metadata is at
  `https://mcp.<base>.duckdns.org/.well-known/oauth-protected-resource/mcp`
  (with a root compatibility variant if needed), advertising resource
  `https://mcp.<base>.duckdns.org/mcp` and authorization server
  `https://auth.<base>.duckdns.org`.
- Authorization server metadata is served at
  `/.well-known/oauth-authorization-server` (and
  `/.well-known/openid-configuration` for clients that probe OIDC discovery)
  with issuer, authorization, token, registration, and optional revocation
  endpoints, supported scopes, PKCE S256, and supported client auth methods.
- Unauthenticated MCP requests return 401 with
  `WWW-Authenticate: Bearer resource_metadata="<metadata URL>"`; no cross-host
  redirects on MCP requests.
- Support authorization code flow with PKCE S256 only (reject `plain`), exact
  `resource` indicators bound to the MCP resource audience, `iss` in the
  authorization response, exact redirect-URI validation, and loopback redirect
  matching with arbitrary ports for local clients.
- Client registration supports all three modes: Client ID Metadata Documents
  (HTTPS client-id URL, safe SSRF-protected/cached fetch and metadata
  validation), Dynamic Client Registration (rate-limited, validated redirect
  URIs, no wildcards beyond loopback semantics), and manually pre-registered
  clients. Public clients use `none` token endpoint auth with PKCE; trusted
  pre-registered confidential clients may be supported with hashed secrets.
- Authorization flow: validate client/redirect/resource/PKCE, render a consent
  page on the auth origin, ask the friend to paste their friend API key once
  per connection, show the key label and effective granted courses, and either
  approve or deny. Invalid/expired/revoked keys fail with a clear error.
  Consent form uses CSRF protection and rate limiting. Authorization errors
  never redirect to an unvalidated URI.
- Persist OAuth clients, authorization codes (single-use, short TTL), access
  tokens (opaque, hashed, ~1 hour), refresh tokens (opaque, hashed, 30 days,
  rotated on use with reuse detection), and a connection/grant record linking
  client, key, authorized course snapshot, and revocation state. Token lookup
  always checks key status/expiry and live scope intersection; connection
  revocation invalidates that client's tokens without affecting other
  connections for the key.
- Refresh reuse detection invalidates the affected refresh token family and
  records an audit event.
- Direct friend API-key bearer auth and OAuth access tokens share the friend
  MCP rate limit and audit identity; OAuth calls include client identity in
  audit details while direct key calls use the key label/actor and no client.

### Usage guidance and connection page

- Add concise server instructions sent in MCP initialization/discovery:
  self-contained in the first 512 characters and under 4,096 characters total,
  describing ATLAS course knowledge, the five read-only tools, approved-content
  scope, citation expectations, and where to find the connect page. No secrets.
- Add an MCP prompts capability with an `atlas_usage` prompt template returning
  the detailed agent guidance, and expose the same text as a copyable prompt in
  the owner key UI and public help page.
- Add a public unauthenticated `/connect` page on `study.<base>` with setup
  steps for ChatGPT web custom connectors, Claude connectors, Claude Code,
  OpenCode, Grok clients, and generic bearer-header MCP clients, plus the
  copyable prompt and the MCP URL. It contains no keys or secrets; the owner UI
  supplies the per-friend key separately.
- Update tool descriptions to be contract-style (what the tool reads/returns,
  not model-directed prompt content), keeping titles and annotations required
  for client presentation.

### Abuse controls and auditing

- Rate-limit external MCP requests per friend key, shared across that key's
  direct and OAuth credentials, with a configurable default around 60 requests
  per minute burst; return 429 with `Retry-After` and audit denials. Keep
  OAuth registration and consent submission rate-limited separately.
- Reuse the existing audit log with explicit events for external MCP tool
  calls (key label/actor, OAuth client identity when present, tool, status,
  error code), key lifecycle changes, authorization grants/denials, token
  issuance/refresh/reuse detection, and connection revocations. Never record
  key or token plaintext.
- Add settings/env configuration for friend rate limits and OAuth token
  lifetimes; defaults are 1-hour access tokens and 30-day rotating refresh
  tokens. No new runtime settings UI is required beyond optional docs/config.

### Public deployment topology (VPS, DuckDNS, Caddy)

- Replace Tailscale Serve with a VPS-oriented deployment: one DuckDNS base
  name whose IPv4 A record points to the VPS; sub-subdomains resolve to the
  same IP. Document the one-time DuckDNS update and firewall rules opening TCP
  80/443. Do not commit DuckDNS tokens; operator docs hold the update command.
- Add a Caddy edge proxy service to Compose on the shared edge network,
  persisting its data/config volumes, publishing host ports 80/443, obtaining
  per-host Let's Encrypt HTTP-01 certificates for exact hostnames, and routing
  by host/path allowlist. Use `X-Forwarded-Proto`, preserve `Host`, and
  sanitize/forward real client IPs with trusted proxy ranges configured for the
  Study app. Add HSTS and standard security headers where appropriate.
- Public routes:
  - `study.<base>`: Study app SPA and `/api/*` (owner auth), public `/connect`,
    and minimal liveness; interactive API docs/OpenAPI disabled; `/mcp/*`
    blocked at the proxy so internal write-capable endpoints are not public.
  - `mcp.<base>`: exact `/mcp` endpoint and path-aware protected-resource
    metadata only.
  - `auth.<base>`: OAuth metadata, authorize/consent, token, registration, and
    revocation endpoints only.
  - `ctrl.<base>`: OpenClaw Control UI on gateway port 18789, including
    WebSocket support, with gateway allowed origins including
    `https://ctrl.<base>`; edge/login rate limiting.
  - `sandbox.<base>`: widget sandbox on gateway port 18790 only, distinct
    origin configured as `mcp.apps.sandboxOrigin`, unauthenticated by design,
    without frame-blocking headers that would break widgets.
  - Everything else, including all other paths/hosts and 9Router, returns 404
    at the public proxy; 9Router stays loopback-only and is reached by SSH
    tunnel for administration.
- Environment/config:
  - `ATLAS_PUBLIC_BASE_URL` equals `https://study.<base>` for citations,
    CSRF/allowed origins, and SPA links; `ATLAS_COOKIE_SECURE=auto` with trusted
    proxy headers so HTTPS sessions get Secure cookies.
  - Replace Tailscale-named `ATLAS_TAILSCALE_CONTROL_UI_ORIGIN` and
    `ATLAS_TAILSCALE_SANDBOX_ORIGIN` with generic configured origins (e.g.
    Control UI and sandbox origins derived from the public base host); update
    OpenClaw gateway allowed origins and `mcp.apps.sandboxOrigin`.
  - Frontend Control UI link resolves the configured public Control UI origin
    (and still handles loopback local development), no hardcoded Tailscale port
    8443 logic; allowed CORS/origin checks accept the public origins.
  - The Caddy proxy image includes rate-limit support (or an equivalent
    deployment mechanism) for public login paths; MCP/rate limits remain
    enforced in the Study service.
- Remove Tailscale integration: delete Serve script and Tailscale-specific
  env/config/compose comments/tests/docs, rewrite deployment docs and tests
  for Caddy/DuckDNS/VPS, update README, GLOSSARY, and operations guidance
  (including SSH tunnel instructions for loopback UIs and changing hostnames
  later). Add a new ADR documenting the public sharing topology and
  superseding the tailnet-only/loopback-only remote-access decisions.

### Owner Settings UI

- Extend the Study app Settings surface with an owner-only API keys section:
  create key (label, course checkboxes, optional expiry), reveal secret once
  with copy and a copyable prompt/connection block, edit label/courses/expiry,
  revoke key, list masked keys with status/last used, and expand a key to list
  OAuth connections with per-connection revoke.
- Show warnings explaining narrowing is immediate, widening requires
  reauthorization, and revoking a key kills its connections.
- Keep the UI consistent with existing Settings design system and i18n;
  public `/connect` page lives in the Study app but is readable without login.

### Data and compatibility

- Add new database tables for friend keys, OAuth clients, authorization codes,
  OAuth tokens/grants (connections), plus indexes and foreign keys; add an
  Alembic migration. Existing `mcp_tokens`, users, sources, wiki, review, quiz,
  progress, and audit tables keep their contracts.
- Existing internal per-scope MCP endpoint behavior, tokens, write tools, and
  scope-guard rules remain unchanged; new sharing code paths must not alter
  internal tutor agents or their tests.

## Testing Decisions

Good tests exercise external behavior at the highest existing seams, using real
PostgreSQL migrations, real HTTP/OAuth/MCP request flows, and real browser
interactions rather than mocking internal helpers. Assertions should cover
observable security boundaries, status codes, response shapes, database-visible
audit effects, and rendered UI behavior.

**Backend HTTP and MCP seam** (existing ASGI app/client fixtures and MCP
streamable-HTTP `ClientSession` tests; extend rather than invent new harnesses):

- Friend key lifecycle via owner-authenticated session APIs: create with label,
  course scopes, expiry; secret returned once and never again; hashed at rest;
  list masks secrets; update scopes/label/expiry; revoke; last-used updates;
  CSRF required on mutations; unauthenticated/unauthorized access rejected.
- CLI parity for key operations and show-once behavior.
- External `/mcp` authentication: missing/invalid/revoked/expired keys return
  401 with `WWW-Authenticate` protected-resource metadata; OAuth and direct key
  tokens both accepted; wrong schemes/query tokens rejected.
- Friend tool surface: list contains exactly the five allowed tools with
  read-only annotations/titles/output schemas; calling by name to any hidden
  write/personal/assessment tool returns unsupported/forbidden; server
  instructions and `atlas_usage` prompt are present.
- Content projection: approved-only and no-note filtering for index/search/get;
  drafts/deprecated/withdrawn hidden; course scope enforcement on search,
  index, get, and source tools; cross-course errors/no-leak behavior; links and
  evidence filtered; personal/restricted still blocked and audited; citations
  use public Study app base URL.
- Protocol compatibility: legacy initialize handshake and `2026-07-28`
  discovery/stateless requests both complete and call tools using the existing
  MCP client tests.
- OAuth flow: metadata discovery, PRM exact `resource` and
  `authorization_servers`, 401 challenge, PKCE S256 required (plain rejected),
  `iss` in response, resource indicator mismatch rejected, exact redirect URI
  validation and loopback arbitrary-port behavior, CIMD fetch/validation/SSRF
  rejection, DCR validation/rate limiting, pre-registered client, consent page
  displaying key courses, valid/invalid/expired/revoked key outcomes, CSRF on
  consent, authorization code single-use/expiry, token exchange, refresh
  rotation and reuse detection, direct key/OAuth authorization identity in
  audit, key revoke/expiry killing tokens, per-connection revoke, narrowing
  scopes immediately and widening needing reauthorization.
- Rate limiting: per-key budget shared across direct and OAuth tokens, 429 with
  `Retry-After`, audit record of denials.
- Existing internal owner MCP tests (per-scope tokens, write tools, tutor/ATLAS
  guards, quiz/progress/modes/sandbox) continue passing unchanged.

**Frontend browser seam** (existing Playwright e2e harness against the running
SPA/backend/worker):

- Owner logs in and opens Settings: creates a friend key selecting courses and
  expiry, sees secret once, copies prompt/connection block, sees masked list and
  last-used, edits label/scope/expiry, sees OAuth connection list and revokes a
  single connection, revokes the key with confirmation warnings, and sees
  inaccessible operations rejected when unauthenticated.
- Public `/connect` page is reachable without login and renders setup sections
  and copyable prompt with no key material.
- Control UI link and system-page link behavior work with configured public
  origins while preserving local loopback development expectations; existing
  shell/system e2e specs are updated for the new origin configuration.

**Deployment/config contract seam** (existing configuration/contract tests,
replacing Tailscale tests):

- Compose/Caddy configuration exposes only the allowed public hosts/paths and
  keeps internal `/mcp/{scope}`, 9Router, and direct service ports loopback;
  required public origins, cookies, forwarded headers, and proxy networks are
  wired.
- Tailscale Serve script/env/tests/docs references and hardcoded port-8443
  frontend behavior are gone; DuckDNS/VPS/Caddy operations docs and new ADR
  exist; OpenClaw config points sandbox origin and allowed origins at the new
  public origins.

Test commands follow existing project practice (`make test`, `make e2e`,
`make lint`, `make typecheck`).

## Out of Scope

- Buying a domain, Cloudflare Named Tunnels, ngrok, Tailscale Funnel, or any
  other paid/tunnel ingress; DuckDNS + Caddy on the VPS is the chosen zero-cost
  topology.
- Friend accounts, passwords, invitations, self-service registration, or
  friends logging into the Study app or Control UI; no TOTP/2FA or IP allowlist.
- Exposing 9Router, its dashboard, or its model API publicly; no changes to
  provider configuration or internal service-to-service auth.
- Any friend write capability, ingestion, settings changes, review decisions,
  quiz generation/attempts/progress, mastery, study history, or personal
  profile access.
- Exposing drafts, student notes, deprecated/withdrawn pages, sensitive
  personal/restricted sources, or internal owner MCP endpoints publicly.
- Legacy HTTP+SSE MCP transport, MCP resources/apps, or new agent behavior;
  Streamable HTTP with tools + prompts + instructions only.
- Changes to ingestion, wiki authoring/approval, search ranking, quiz/progress
  logic, OpenClaw agents, or backup/restore workflows beyond origin/path wiring
  needed for the public deployment.
- A usage analytics dashboard beyond the existing audit log/CLI inspection.

## Further Notes

- This spec contradicts the previous local-first/loopback and tailnet-only
  deployment decisions in ADR-0001 and ADR-0016's Tailscale-specific sandbox
  origin wording; ADR-0004's loopback-only 9Router posture is preserved. Add a
  new ADR (and update docs/GLOSSARY terms such as the friend MCP endpoint,
  friend API key, and public origins) rather than silently rewriting history.
- Free DuckDNS has no SLA and can disappear or be blocked by some networks;
  centralize the base hostnames in configuration so migrating to a purchased
  domain later is a small operational change. Verify client flows before
  relying on it for many friends.
- Vendor constraints as of December 2026: ChatGPT custom connectors are
  OAuth-or-no-auth on Business/Enterprise/Edu web only and reject static API
  keys/custom headers; Claude web/desktop connectors support public HTTPS,
  OAuth CIMD/DCR, and static headers; Claude Code/OpenCode/Grok clients support
  public HTTPS/local paths and headers/OAuth; OpenAI/Anthropic docs still
  reference older MCP lifecycle details, so dual protocol support is required.
- The Study app is now publicly reachable at its login page with the single
  owner password and existing controls; only the owner can ingest or manage
  keys. Ensure the VPS deployment sets `ATLAS_PUBLIC_BASE_URL` to the public
  Study app HTTPS origin and updates secrets/credentials from any local setup.
  Public Control UI access can reach write-capable agents, so keep its gateway
  token strong and rotate it if needed.
- Existing owner operators may continue using existing per-scope MCP tokens
  internally; no migration of those tokens is required.
