# 01: Generic public-origin configuration and Control UI links

**What to build:** The Study app's sharing and link behavior is driven by generic configured public origins rather than Tailscale-specific names or hardcoded ports. An owner can configure a public Study base, Control UI origin, widget sandbox origin, and extra allowed origins; the in-app Control UI link opens the configured origin while local loopback development keeps its direct loopback behavior; allowed-origin CSRF/WebApp checks accept configured public origins; and the OpenClaw gateway configuration accepts its allowed origins and sandbox origin from generic settings. No public exposure is added yet.

**Blocked by:** None (can start immediately).

**Status:** ready-for-agent

- [ ] Tailscale-named origin settings on the Study service and OpenClaw deployment configuration are replaced by generic configurable public-origin settings (Study base, Control UI origin, sandbox origin, extra allowed origins) with sensible loopback defaults for local development.
- [ ] The frontend derives the Control UI link from the configured public Control UI origin and otherwise falls back to loopback behavior; the hardcoded Tailscale HTTPS port-8443 rule is gone.
- [ ] Study service origin checks (CORS, CSRF, WebApp links) accept the configured public Study, Control UI, and extra origins without reflecting arbitrary origins.
- [ ] OpenClaw gateway allowed origins and widget sandbox origin are generated from the configured public origins while default local development still works.
- [ ] Configuration validation rejects malformed origins and missing scheme/host inputs with clear messages.
- [ ] Configuration tests and Playwright e2e cover generic public origins, loopback fallback, and the Control UI link behavior; existing internal MCP, auth, and widget embedding behavior remain unchanged.
