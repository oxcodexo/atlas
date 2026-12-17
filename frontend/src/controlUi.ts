export interface BrowserOrigin {
  protocol: string;
  hostname: string;
}

const LOOPBACK_HOSTS = new Set(["127.0.0.1", "localhost", "::1"]);

const DEFAULT_CONTROL_UI_PORTS = {
  "http:": "18789",
  "https:": "8443",
} as const;

function withoutIpv6Brackets(hostname: string): string {
  return hostname.replace(/^\[(.*)\]$/, "$1");
}

function hostnameForUrl(hostname: string): string {
  const bare = withoutIpv6Brackets(hostname);
  return bare.includes(":") ? `[${bare}]` : bare;
}

/**
 * Direct loopback keeps the local Control UI port over HTTP. A Tailscale Serve
 * HTTPS origin uses the pinned remote port from the deployment contract.
 */
function controlUiOrigin(origin: BrowserOrigin): string {
  const protocol = origin.protocol === "https:" ? "https:" : "http:";
  const port = DEFAULT_CONTROL_UI_PORTS[protocol];
  return `${protocol}//${hostnameForUrl(origin.hostname)}:${port}`;
}

export function studySessionUrl(
  origin: BrowserOrigin = window.location,
  draft?: string | null,
): string {
  const base = `${controlUiOrigin(origin)}/chat/atlas`;
  if (!draft) {
    return base;
  }
  return `${base}?draft=${encodeURIComponent(draft)}`;
}

export function studySessionDraftUrl(
  draft: string,
  origin: BrowserOrigin = window.location,
): string {
  return studySessionUrl(origin, draft);
}

export function isLoopbackOrigin(origin: BrowserOrigin = window.location): boolean {
  return LOOPBACK_HOSTS.has(withoutIpv6Brackets(origin.hostname));
}
