export type ServiceStatus = "ok" | "degraded" | "down";

export interface ServiceHealth {
  status: ServiceStatus;
  detail: string;
  latency_ms?: number;
  http_status?: number;
  migration?: string | null;
  worker_id?: string;
  last_seen_at?: string | null;
  age_seconds?: number;
  version?: string;
}

export interface HealthSnapshot {
  checked_at: string;
  overall_status: ServiceStatus;
  services: Record<string, ServiceHealth>;
}

export type DoctorCheckStatus = "pass" | "fail";
export type DoctorRunStatus = "passed" | "failed";

export interface DoctorCheck {
  key: string;
  status: DoctorCheckStatus;
  message: string;
  model: string | null;
  latency_ms: number;
  dimension: number | null;
  code: string | null;
}

export interface DoctorRun {
  id: string;
  status: DoctorRunStatus;
  chat_model: string;
  embedding_model: string;
  embedding_dimension: number | null;
  checks: DoctorCheck[];
  started_at: string;
  finished_at: string;
}

export interface PinnedModels {
  chat_model: string;
  embedding_model: string;
  embedding_dimension: number;
  run_id: string;
  checked_at: string;
}

export interface DoctorSnapshot {
  run: DoctorRun | null;
  pinned: PinnedModels | null;
}

export interface User {
  id: number;
  username: string;
}

export interface Session {
  user: User;
  csrf_token: string;
  expires_at: string;
}

const CSRF_COOKIE = "atlas_csrf";
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);
let csrfToken: string | null = null;

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(message: string, code: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
  }
}

export function readCookie(name: string): string | null {
  const prefix = `${name}=`;
  for (const part of document.cookie.split(";")) {
    const value = part.trim();
    if (value.startsWith(prefix)) {
      return decodeURIComponent(value.slice(prefix.length));
    }
  }
  return null;
}

async function fetchCsrfToken(): Promise<string> {
  const response = await fetch("/api/auth/csrf", { credentials: "same-origin" });
  if (!response.ok) {
    throw new ApiError("Impossible d'initialiser la protection CSRF.", "auth.csrf_unavailable", response.status);
  }
  const body = (await response.json()) as { csrf_token: string };
  csrfToken = body.csrf_token;
  return body.csrf_token;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers = new Headers(options.headers);
  if (options.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  if (!SAFE_METHODS.has(method)) {
    // Prefer the cookie: it is what the server's double-submit check sees.
    csrfToken = readCookie(CSRF_COOKIE) ?? csrfToken;
    if (!csrfToken) {
      csrfToken = await fetchCsrfToken();
    }
    headers.set("X-CSRF-Token", csrfToken);
  }

  const response = await fetch(path, {
    ...options,
    method,
    headers,
    credentials: "same-origin",
  });

  if (response.status === 204) {
    return undefined as T;
  }

  const body = (await response.json().catch(() => null)) as
    | { error?: { code?: string; message?: string } }
    | null;

  if (!response.ok) {
    throw new ApiError(
      body?.error?.message ?? "La requête a échoué.",
      body?.error?.code ?? "http.error",
      response.status,
    );
  }

  return body as T;
}

export async function login(username: string, password: string): Promise<Session> {
  await fetchCsrfToken();
  const session = await request<Session>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
  csrfToken = session.csrf_token;
  return session;
}

export async function getSession(): Promise<Session> {
  const session = await request<Session>("/api/auth/session");
  csrfToken = session.csrf_token;
  return session;
}

export async function logout(): Promise<void> {
  await request<void>("/api/auth/logout", { method: "POST" });
  csrfToken = null;
}

export async function getHealth(): Promise<HealthSnapshot> {
  return request<HealthSnapshot>("/api/system/health");
}

export async function getDoctor(): Promise<DoctorSnapshot> {
  return request<DoctorSnapshot>("/api/system/doctor");
}

export async function runDoctor(): Promise<DoctorSnapshot> {
  return request<DoctorSnapshot>("/api/system/doctor", { method: "POST" });
}
