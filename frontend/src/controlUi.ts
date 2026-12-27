export interface BrowserOrigin {
  protocol: string;
  hostname: string;
}

export interface PublicOriginConfig {
  public_base_url: string;
  control_ui_origin: string;
  sandbox_origin: string;
}

const LOOPBACK_HOSTS = new Set(["127.0.0.1", "localhost", "::1"]);
const DIRECT_CONTROL_UI_PORT = "18789";
const DEFAULT_CONTROL_UI_ORIGIN = `http://127.0.0.1:${DIRECT_CONTROL_UI_PORT}`;

let configuredControlUiOrigin: string | null = null;
let publicConfigPromise: Promise<PublicOriginConfig | null> | null = null;
const listeners = new Set<() => void>();

function withoutIpv6Brackets(hostname: string): string {
  return hostname.replace(/^\[(.*)\]$/, "$1");
}

function hostnameForUrl(hostname: string): string {
  const bare = withoutIpv6Brackets(hostname);
  return bare.includes(":") ? `[${bare}]` : bare;
}

function normalizeOrigin(value: unknown): string | null {
  if (typeof value !== "string") {
    return null;
  }
  try {
    const parsed = new URL(value.trim());
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return null;
    }
    return parsed.origin;
  } catch {
    return null;
  }
}

function notifyPublicConfigListeners(): void {
  for (const listener of listeners) {
    listener();
  }
}

export function subscribePublicConfig(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function getConfiguredControlUiOrigin(): string | null {
  return configuredControlUiOrigin;
}

export async function loadPublicConfig(): Promise<PublicOriginConfig | null> {
  if (publicConfigPromise) {
    return publicConfigPromise;
  }

  publicConfigPromise = (async () => {
    try {
      const response = await fetch("/api/config", {
        credentials: "same-origin",
      });
      if (!response.ok) {
        return null;
      }
      const body = (await response.json()) as Partial<PublicOriginConfig>;
      const controlUiOrigin = normalizeOrigin(body.control_ui_origin);
      if (!controlUiOrigin) {
        return null;
      }
      if (controlUiOrigin !== configuredControlUiOrigin) {
        configuredControlUiOrigin = controlUiOrigin;
        notifyPublicConfigListeners();
      }
      return {
        public_base_url: typeof body.public_base_url === "string" ? body.public_base_url : "",
        control_ui_origin: controlUiOrigin,
        sandbox_origin: typeof body.sandbox_origin === "string" ? body.sandbox_origin : "",
      };
    } catch {
      return null;
    }
  })();

  const result = await publicConfigPromise;
  if (result === null) {
    // Allow a later mount to retry after a transient or unavailable config
    // endpoint instead of caching the failure for the whole page session.
    publicConfigPromise = null;
  }
  return result;
}

/**
 * The public Control UI origin comes from backend configuration. Local
 * loopback development keeps the direct loopback port, and a missing config
 * falls back to the loopback Control UI instead of guessing host ports.
 */
function controlUiOrigin(
  origin: BrowserOrigin,
  configuredOrigin?: string | null,
): string {
  const configured = normalizeOrigin(configuredOrigin);
  // The default loopback origin keeps local development on the browser's own
  // loopback hostname (127.0.0.1 or localhost). Any explicitly different
  // configured origin, including another loopback port, wins.
  if (configured && !(isLoopbackOrigin(origin) && configured === DEFAULT_CONTROL_UI_ORIGIN)) {
    return configured;
  }
  if (isLoopbackOrigin(origin)) {
    return `http://${hostnameForUrl(origin.hostname)}:${DIRECT_CONTROL_UI_PORT}`;
  }
  return DEFAULT_CONTROL_UI_ORIGIN;
}

export function studySessionUrl(
  origin: BrowserOrigin = window.location,
  draft?: string | null,
  configuredOrigin: string | null = configuredControlUiOrigin,
): string {
  const base = `${controlUiOrigin(origin, configuredOrigin)}/chat/atlas`;
  if (!draft) {
    return base;
  }
  return `${base}?draft=${encodeURIComponent(draft)}`;
}

export function isLoopbackOrigin(origin: BrowserOrigin = window.location): boolean {
  return LOOPBACK_HOSTS.has(withoutIpv6Brackets(origin.hostname));
}
