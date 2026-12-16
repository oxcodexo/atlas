export interface BrowserOrigin {
  protocol: string;
  hostname: string;
}

const LOOPBACK_HOSTS = new Set(["127.0.0.1", "localhost", "::1"]);

const DEFAULT_CONTROL_UI_PORTS = {
  "http:": "18789",
  "https:": "8443",
} as const;

function bareHostname(hostname: string): string {
  return hostname.replace(/^\[(.*)\]$/, "$1");
}

function urlHostname(hostname: string): string {
  const bare = bareHostname(hostname);
  return bare.includes(":") ? `[${bare}]` : bare;
}

/**
 * Direct loopback keeps the local Control UI port over HTTP. A Tailscale Serve
 * HTTPS origin uses the pinned remote port from the deployment contract.
 */
export function controlUiOrigin(origin: BrowserOrigin = window.location): string {
  const protocol = origin.protocol === "https:" ? "https:" : "http:";
  const port = DEFAULT_CONTROL_UI_PORTS[protocol];
  return `${protocol}//${urlHostname(origin.hostname)}:${port}`;
}

export function studySessionUrl(origin: BrowserOrigin = window.location): string {
  return `${controlUiOrigin(origin)}/chat/atlas`;
}

export function isLoopbackOrigin(origin: BrowserOrigin = window.location): boolean {
  return LOOPBACK_HOSTS.has(bareHostname(origin.hostname));
}
