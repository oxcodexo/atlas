export type ServiceStatus = "ok" | "degraded" | "down";

export interface ServiceHealth {
  status: ServiceStatus;
  code: string;
  params: Record<string, unknown>;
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
  params?: Record<string, unknown>;
  blocked?: boolean;
  technical_detail?: string | null;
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
  language: "en" | "fr";
  is_owner: boolean;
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
  readonly details: Record<string, unknown>;

  constructor(
    message: string,
    code: string,
    status: number,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
    this.details = details;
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
    throw new ApiError(
      "Unable to initialize CSRF protection.",
      "auth.csrf_unavailable",
      response.status,
    );
  }
  const body = (await response.json()) as { csrf_token: string };
  csrfToken = body.csrf_token;
  return body.csrf_token;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers = new Headers(options.headers);
  if (
    options.body !== undefined &&
    !(options.body instanceof FormData) &&
    !headers.has("Content-Type")
  ) {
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
    | {
        error?: {
          code?: string;
          message?: string;
          details?: Record<string, unknown>;
        };
      }
    | null;

  if (!response.ok) {
    throw new ApiError(
      body?.error?.message ?? "The request failed.",
      body?.error?.code ?? "http.error",
      response.status,
      body?.error?.details ?? {},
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

export async function updateLanguage(
  language: User["language"],
): Promise<User> {
  return request<User>("/api/auth/me", {
    method: "PATCH",
    body: JSON.stringify({ language }),
  });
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

export type BackupStatus = "running" | "succeeded" | "failed";
export type RestoreTestStatus = "running" | "succeeded" | "failed";

export interface BackupRun {
  id: string;
  trigger: string;
  status: BackupStatus;
  snapshot_id: string | null;
  size_bytes: number | null;
  database_bytes: number | null;
  wiki_bytes: number | null;
  sources_bytes: number | null;
  config_bytes: number | null;
  error: string | null;
  created_at: string;
  finished_at: string | null;
  pruned_at: string | null;
}

export interface RestoreTest {
  id: string;
  backup_run_id: string | null;
  status: RestoreTestStatus;
  details: Record<string, unknown>;
  error: string | null;
  duration_ms: number | null;
  created_at: string;
  finished_at: string | null;
}

export interface BackupSnapshot {
  configured: boolean;
  latest: BackupRun | null;
  items: BackupRun[];
  last_restore_test: RestoreTest | null;
  last_successful_restore_test: RestoreTest | null;
  restore_tests: RestoreTest[];
  retention: { daily: number; weekly: number; monthly: number };
}

export interface AuditEntry {
  id: number;
  actor: string;
  action: string;
  target_type: string;
  target_id: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface UsageSummary {
  days: number;
  summary: {
    calls: number;
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
    average_latency_ms: number;
    estimated_cost_usd: number | null;
  };
  items: UsageEvent[];
}

export interface UsageEvent {
  id: number;
  actor: string;
  task: string;
  model: string;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  latency_ms: number;
  estimated_cost_usd: number | null;
  request_id: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export async function getBackups(): Promise<BackupSnapshot> {
  return request<BackupSnapshot>("/api/system/backups");
}

export async function getAudit(limit = 10): Promise<{ items: AuditEntry[] }> {
  return request<{ items: AuditEntry[] }>(`/api/system/audit?limit=${limit}`);
}

export async function getUsage(days = 30): Promise<UsageSummary> {
  return request<UsageSummary>(`/api/system/usage?days=${days}`);
}

export type SourceStatus =
  | "queued"
  | "processing"
  | "ready"
  | "failed"
  | "superseded";

export type SourceCourse =
  | "ada"
  | "euler"
  | "turing"
  | "codd"
  | "shannon"
  | "berners";

export type SourceKind = "slides" | "td" | "exam" | "external" | "notes";
export type SourceFormat =
  | "pdf"
  | "docx"
  | "pptx"
  | "md"
  | "image"
  | "other";
export type SourceSensitivity = "course" | "personal" | "restricted";
export type SourceEngine = "docling" | "llamaparse";

export interface SourceJob {
  id: string;
  kind: string;
  status: "queued" | "running" | "succeeded" | "failed" | "dead" | "cancelled";
  progress: number;
  stage: string | null;
  attempts: number;
  max_attempts: number;
  last_error: string | null;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface SourceBlock {
  kind: "text" | "table" | "formula" | string;
  text: string;
  markdown: string;
  bbox: [number, number, number, number] | null;
}

export interface SourcePage {
  id: string;
  page_number: number;
  engine: SourceEngine;
  markdown: string;
  text: string;
  quality_score: number;
  quality_status: "pass" | "failed" | string;
  language: string | null;
  width: number | null;
  height: number | null;
  blocks: SourceBlock[];
  created_at: string | null;
  updated_at: string | null;
}

export interface Source {
  id: string;
  document_id: string;
  course: SourceCourse;
  kind: SourceKind;
  sensitivity: SourceSensitivity;
  title: string;
  filename: string;
  media_type: string;
  format: SourceFormat;
  sha256: string;
  size_bytes: number;
  version: number;
  status: SourceStatus;
  page_count: number | null;
  created_at: string | null;
  updated_at: string | null;
  trashed_at: string | null;
  job: SourceJob | null;
  pages?: SourcePage[];
}

export interface SourceList {
  items: Source[];
}

export interface PurgeCitingPage {
  id: string;
  title: string;
  path: string;
  course: SourceCourse;
  type: string;
  status: string;
}

export interface PurgedSourceFile {
  sha256: string;
  path: string;
  shared: boolean;
  deleted: boolean | null;
  reason?: string;
  error?: string;
}

export interface PurgeSourceResult {
  source_id: string;
  document_id: string;
  versions_removed: number;
  pages_removed: number;
  chunks_removed: number;
  embeddings_removed: number;
  wiki_page: {
    id: string;
    path: string;
    commit: string | null;
    status: string;
  } | null;
  stored_files: PurgedSourceFile[];
  audit_id: number;
}

export interface UploadSourceInput {
  file: File;
  title: string;
  course: SourceCourse;
  kind: SourceKind;
  sensitivity: SourceSensitivity;
}

export type SourceBatchState =
  | "queued"
  | "converting"
  | "ready"
  | "failed"
  | "superseded"
  | "trashed"
  | "duplicate"
  | "skipped";

export type SourceBatchStatus = "queued" | "processing" | "completed";

export interface SourceBatchError {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

export interface SourceBatchDuplicate {
  existing_source_id: string;
  existing_source_title: string | null;
  existing_source_course: SourceCourse | null;
  existing_source_version: number | null;
  decision: "skip" | "add_version" | null;
  pending: boolean;
}

export interface SourceBatchItem {
  id: string;
  batch_id: string;
  position: number;
  filename: string;
  title: string;
  course: SourceCourse;
  kind: SourceKind;
  sensitivity: SourceSensitivity;
  media_type: string | null;
  format: SourceFormat;
  sha256: string | null;
  size_bytes: number | null;
  status: SourceStatus | "trashed" | "duplicate" | "skipped";
  state: SourceBatchState;
  progress: number;
  stage: string | null;
  retryable: boolean;
  error: SourceBatchError | null;
  duplicate: SourceBatchDuplicate | null;
  source_id: string | null;
  source: Source | null;
  job: SourceJob | null;
}

export interface SourceBatch {
  id: string;
  default_course: SourceCourse;
  default_sensitivity: SourceSensitivity;
  status: SourceBatchStatus;
  completed: boolean;
  total_count: number;
  ready_count: number;
  failed_count: number;
  in_flight_count: number;
  draft_prompt: string | null;
  created_at: string | null;
  updated_at: string | null;
  items: SourceBatchItem[];
}

export interface SourceBatchList {
  items: SourceBatch[];
}

export interface UploadSourceBatchItemInput {
  title: string;
  course: SourceCourse;
  kind: SourceKind;
  sensitivity: SourceSensitivity;
}

export interface UploadSourceBatchInput {
  files: File[];
  defaultCourse: SourceCourse;
  defaultSensitivity: SourceSensitivity;
  items: UploadSourceBatchItemInput[];
}

export async function listSources(
  view: "active" | "trash" = "active",
): Promise<SourceList> {
  const query = view === "trash" ? "?view=trash" : "";
  return request<SourceList>(`/api/sources${query}`);
}

export async function getSource(sourceId: string): Promise<Source> {
  return request<Source>(`/api/sources/${sourceId}`);
}

export async function uploadSource(input: UploadSourceInput): Promise<Source> {
  const body = new FormData();
  body.set("file", input.file);
  body.set("title", input.title);
  body.set("course", input.course);
  body.set("kind", input.kind);
  body.set("sensitivity", input.sensitivity);
  return request<Source>("/api/sources", { method: "POST", body });
}

export async function listSourceBatches(): Promise<SourceBatchList> {
  return request<SourceBatchList>("/api/sources/batches");
}

export async function uploadSourceBatch(
  input: UploadSourceBatchInput,
): Promise<SourceBatch> {
  const body = new FormData();
  body.set("default_course", input.defaultCourse);
  body.set("default_sensitivity", input.defaultSensitivity);
  body.set("items", JSON.stringify(input.items));
  for (const file of input.files) {
    body.append("files", file);
  }
  return request<SourceBatch>("/api/sources/batches", {
    method: "POST",
    body,
  });
}

export async function retrySourceBatchItem(
  batchId: string,
  itemId: string,
): Promise<SourceBatch> {
  return request<SourceBatch>(
    `/api/sources/batches/${batchId}/items/${itemId}/retry`,
    { method: "POST" },
  );
}

export async function decideSourceBatchDuplicate(
  batchId: string,
  itemId: string,
  decision: "skip" | "add_version",
): Promise<SourceBatch> {
  return request<SourceBatch>(
    `/api/sources/batches/${batchId}/items/${itemId}/duplicate`,
    {
      method: "POST",
      body: JSON.stringify({ decision }),
    },
  );
}

export async function uploadSourceVersion(
  sourceId: string,
  file: File,
): Promise<Source> {
  const body = new FormData();
  body.set("file", file);
  return request<Source>(`/api/sources/${sourceId}/versions`, {
    method: "POST",
    body,
  });
}

export async function reingestSource(sourceId: string): Promise<Source> {
  return request<Source>(`/api/sources/${sourceId}/reingest`, {
    method: "POST",
  });
}

export interface UpdateSourceMetadataInput {
  title?: string;
  course?: SourceCourse;
  kind?: SourceKind;
  sensitivity?: SourceSensitivity;
  sensitivity_acknowledged?: boolean;
}

export async function updateSourceMetadata(
  sourceId: string,
  input: UpdateSourceMetadataInput,
): Promise<Source> {
  return request<Source>(`/api/sources/${sourceId}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}

export async function trashSource(sourceId: string): Promise<Source> {
  return request<Source>(`/api/sources/${sourceId}/trash`, {
    method: "POST",
  });
}

export async function restoreSource(sourceId: string): Promise<Source> {
  return request<Source>(`/api/sources/${sourceId}/restore`, {
    method: "POST",
  });
}

export async function purgeSource(sourceId: string): Promise<PurgeSourceResult> {
  return request<PurgeSourceResult>(`/api/sources/${sourceId}/purge`, {
    method: "POST",
  });
}

export interface SourceSearchSummary {
  id: string;
  course: SourceCourse;
  kind: SourceKind;
  sensitivity: SourceSensitivity;
  title: string;
  filename: string;
  media_type: string;
  format: SourceFormat;
  version: number;
  page_count: number | null;
  status: SourceStatus;
}

export interface SourceSearchResult {
  chunk_id: string;
  chunk_index: number;
  text: string;
  snippet: string;
  score: number;
  page: number;
  bbox: [number, number, number, number];
  citation_anchor: string;
  citation_url: string;
  source_id: string;
  course: SourceCourse;
  kind: SourceKind;
  format: SourceFormat;
  source: SourceSearchSummary;
}

export interface SourceSearchInput {
  q: string;
  course?: SourceCourse | "all";
  kind?: SourceKind | "all";
  format?: SourceFormat | "all";
  limit?: number;
}

export type SearchMatch = "fulltext" | "vector";

export interface Diagnostic {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

export interface HybridSourceSearchResult extends SourceSearchResult {
  result_type: "source";
  result_id: string;
  status: SourceStatus;
  evidence: WikiResolvedEvidence[];
  matched_by: SearchMatch[];
  rrf_score: number;
  boost: number;
}

export interface HybridWikiSearchResult {
  result_type: "wiki";
  result_id: string;
  id: string;
  course: SourceCourse;
  type: WikiPageType;
  title: string;
  origin: WikiOrigin;
  ai_generated: boolean;
  status: WikiStatus;
  path: string;
  snippet: string;
  citation_anchor: string;
  citation_url: string;
  evidence: WikiResolvedEvidence[];
  score: number;
  rrf_score: number;
  boost: number;
  matched_by: SearchMatch[];
}

export type HybridSearchResult =
  | HybridSourceSearchResult
  | HybridWikiSearchResult;

export interface HybridSearchResponse {
  query: string;
  degraded: boolean;
  degraded_reason: string | null;
  degraded_error: Diagnostic | null;
  embedding_model: string;
  items: HybridSearchResult[];
}

export async function searchHybrid(
  input: SourceSearchInput,
): Promise<HybridSearchResponse> {
  const params = new URLSearchParams({ q: input.q });
  if (input.course && input.course !== "all") {
    params.set("course", input.course);
  }
  if (input.kind && input.kind !== "all") {
    params.set("kind", input.kind);
  }
  if (input.format && input.format !== "all") {
    params.set("format", input.format);
  }
  if (input.limit) {
    params.set("limit", String(input.limit));
  }
  return request<HybridSearchResponse>(`/api/search?${params.toString()}`);
}

export type SettingSource = "database" | "environment" | "default";
export type SettingConstraints =
  | { type: "boolean" }
  | { type: "number"; minimum: number; maximum: number };

export interface RuntimeSetting<T extends boolean | number> {
  effective: T;
  default: T;
  reset_value: T;
  source: SettingSource;
  constraints: SettingConstraints;
}

export interface IngestionSettings {
  formula_enrichment: RuntimeSetting<boolean>;
  llamaparse_fallback_enabled: RuntimeSetting<boolean>;
  quality_threshold: RuntimeSetting<number>;
}

export interface SettingsSnapshot {
  ingestion: IngestionSettings;
}

export interface IngestionSettingsUpdate {
  formula_enrichment: boolean;
  llamaparse_fallback_enabled: boolean;
  quality_threshold: number;
}

export async function getSettings(): Promise<SettingsSnapshot> {
  return request<SettingsSnapshot>("/api/settings");
}

export async function saveIngestionSettings(
  values: IngestionSettingsUpdate,
): Promise<SettingsSnapshot> {
  return request<SettingsSnapshot>("/api/settings/ingestion", {
    method: "PUT",
    body: JSON.stringify(values),
  });
}

export async function resetIngestionSettings(): Promise<SettingsSnapshot> {
  return request<SettingsSnapshot>("/api/settings/ingestion", {
    method: "DELETE",
  });
}

export type FriendApiKeyStatus = "active" | "expired" | "revoked";

export interface FriendApiKey {
  id: string;
  label: string;
  note: string | null;
  course_scopes: SourceCourse[];
  expires_at: string | null;
  created_at: string;
  updated_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
  status: FriendApiKeyStatus;
  secret_masked: string;
}

export interface FriendKeyConnection {
  id: string;
  client_id: string;
  client_name: string;
  course_scopes: SourceCourse[];
  effective_course_scopes: SourceCourse[];
  created_at: string;
  last_used_at: string | null;
  status:
    | "active"
    | "no_courses"
    | "expired"
    | "revoked"
    | "key_revoked"
    | "key_expired";
}

export interface FriendApiKeyCreated extends FriendApiKey {
  secret: string;
}

export interface FriendApiKeyCreateInput {
  label: string;
  course_scopes: SourceCourse[] | ["all"];
  expires_at?: string | null;
  note?: string | null;
}

export interface FriendApiKeyUpdateInput {
  label?: string;
  course_scopes?: SourceCourse[] | ["all"];
  expires_at?: string | null;
  note?: string | null;
}

export interface ConnectInfo {
  mcp_url: string;
  prompt: string;
}

export async function getConnectInfo(): Promise<ConnectInfo> {
  return request<ConnectInfo>("/api/connect");
}

export async function getFriendKeys(): Promise<FriendApiKey[]> {
  const body = await request<{ items: FriendApiKey[] }>("/api/friend-keys");
  return body.items;
}

export async function createFriendKey(
  values: FriendApiKeyCreateInput,
): Promise<FriendApiKeyCreated> {
  return request<FriendApiKeyCreated>("/api/friend-keys", {
    method: "POST",
    body: JSON.stringify(values),
  });
}

export async function updateFriendKey(
  keyId: string,
  values: FriendApiKeyUpdateInput,
): Promise<FriendApiKey> {
  return request<FriendApiKey>(
    `/api/friend-keys/${encodeURIComponent(keyId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(values),
    },
  );
}

export async function revokeFriendKey(keyId: string): Promise<FriendApiKey> {
  return request<FriendApiKey>(
    `/api/friend-keys/${encodeURIComponent(keyId)}/revoke`,
    { method: "POST" },
  );
}

export async function getFriendKeyConnections(
  keyId: string,
): Promise<FriendKeyConnection[]> {
  const body = await request<{ items: FriendKeyConnection[] }>(
    `/api/friend-keys/${encodeURIComponent(keyId)}/connections`,
  );
  return body.items;
}

export async function revokeFriendKeyConnection(
  keyId: string,
  connectionId: string,
): Promise<FriendKeyConnection> {
  return request<FriendKeyConnection>(
    `/api/friend-keys/${encodeURIComponent(keyId)}/connections/${encodeURIComponent(connectionId)}/revoke`,
    { method: "POST" },
  );
}

export type InternalMcpTokenStatus = "active" | "revoked" | "unconfigured";

export interface InternalMcpToken {
  scope: "all";
  configured: boolean;
  status: InternalMcpTokenStatus;
  scopes: string[];
  env_var: string;
  secret_masked: string | null;
  created_at: string | null;
  rotated_at: string | null;
  revoked_at: string | null;
}

export interface InternalMcpTokenRotated extends InternalMcpToken {
  secret: string;
}

export async function getInternalMcpToken(): Promise<InternalMcpToken> {
  return request<InternalMcpToken>("/api/internal-mcp-token");
}

export async function rotateInternalMcpToken(): Promise<InternalMcpTokenRotated> {
  return request<InternalMcpTokenRotated>("/api/internal-mcp-token/rotate", {
    method: "POST",
  });
}

export async function revokeInternalMcpToken(): Promise<InternalMcpToken> {
  return request<InternalMcpToken>("/api/internal-mcp-token/revoke", {
    method: "POST",
  });
}

export type WikiPageType =
  | "concept"
  | "source"
  | "synthesis"
  | "report"
  | "note";
export type WikiOrigin = "official" | "external" | "student" | "ai" | "mixed";
export type WikiStatus = "draft" | "approved" | "deprecated" | "withdrawn";

export interface WikiEvidence {
  source_id: string;
  page: number;
  quote: string;
  bbox: [number, number, number, number];
}

export interface WikiPageSummary {
  id: string;
  course: SourceCourse;
  type: WikiPageType;
  title: string;
  origin: WikiOrigin;
  ai_generated: boolean;
  status: WikiStatus;
  path: string;
  snippet: string;
  score: number;
}

export interface WikiPage extends WikiPageSummary {
  body: string;
  editable: boolean;
  links: Record<string, string>;
  deleted_links: string[];
  frontmatter: Record<string, unknown>;
  reviewed_by: string | null;
  reviewed_at: string | null;
  sources: WikiEvidence[];
  concepts: string[];
  tags: string[];
  aliases?: string[];
  created_at: string | null;
  updated_at: string | null;
}

export interface WikiListResponse {
  query: string;
  items: WikiPageSummary[];
}

export interface WikiPageResponse {
  page: WikiPage;
}

export interface WikiLintFinding {
  code: string;
  severity: "error" | "warning";
  page_id: string | null;
  path: string | null;
  message: string;
  details: Record<string, unknown>;
}

export interface WikiLintReport {
  findings: WikiLintFinding[];
  counts: { error: number; warning: number };
  checked_at: string;
}

export interface WikiWriteResponse extends WikiPageResponse {
  lint: WikiLintReport;
  commit: string | null;
}

export interface WikiHistoryItem {
  commit: string;
  short_commit: string;
  author: string;
  created_at: string;
  subject: string;
  message: string;
  action: string;
  status: WikiStatus | null;
}

export interface WikiHistoryResponse {
  items: WikiHistoryItem[];
}

export interface WikiEvidenceIssue {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

export interface WikiResolvedEvidence {
  source_id: string;
  page: number | null;
  quote: string;
  bbox: [number, number, number, number];
  resolved: boolean;
  issues: WikiEvidenceIssue[];
  citation_anchor: string | null;
  citation_url: string | null;
  source: {
    id: string;
    course: SourceCourse;
    kind: SourceKind;
    title: string;
    filename: string;
    version: number;
    status: SourceStatus;
  } | null;
  source_page_id: string | null;
}

export interface WikiEvidenceReport {
  page_id: string;
  items: WikiResolvedEvidence[];
  summary: {
    total: number;
    resolved: number;
    broken: number;
    missing_evidence: boolean;
    requires_evidence: boolean;
    uncited_pages: number[];
  };
  checked_at: string;
}

export interface WikiListInput {
  q?: string;
  course?: SourceCourse | "all";
  type?: WikiPageType | "all";
  status?: WikiStatus | "all";
  limit?: number;
}

export async function listWikiPages(
  input: WikiListInput = {},
): Promise<WikiListResponse> {
  const params = new URLSearchParams();
  if (input.q) {
    params.set("q", input.q);
  }
  if (input.course && input.course !== "all") {
    params.set("course", input.course);
  }
  if (input.type && input.type !== "all") {
    params.set("type", input.type);
  }
  if (input.status && input.status !== "all") {
    params.set("status", input.status);
  }
  if (input.limit) {
    params.set("limit", String(input.limit));
  }
  const query = params.toString();
  return request<WikiListResponse>(
    `/api/wiki/pages${query ? `?${query}` : ""}`,
  );
}

export async function getWikiPage(pageId: string): Promise<WikiPageResponse> {
  return request<WikiPageResponse>(
    `/api/wiki/pages/${encodeURIComponent(pageId)}`,
  );
}

export async function getWikiEvidence(
  pageId: string,
): Promise<WikiEvidenceReport> {
  return request<WikiEvidenceReport>(
    `/api/wiki/pages/${encodeURIComponent(pageId)}/evidence`,
  );
}

export interface WikiDeleteIncomingLink {
  id: string;
  title: string;
  path: string;
  course: SourceCourse;
  type: WikiPageType;
  status: WikiStatus;
  targets: string[];
}

export interface WikiDeletePendingReview {
  id: string;
  kind: ReviewKind;
  target_id: string;
  course: SourceCourse;
  tier: ReviewTier;
  status: ReviewStatus;
  title: string;
  requester: string;
  assignee: string | null;
  reason: string | null;
  created_at: string | null;
}

export interface WikiDeleteImpact {
  page: WikiPageSummary;
  incoming_links: WikiDeleteIncomingLink[];
  pending_reviews: WikiDeletePendingReview[];
}

export type DeletedWikiPage = Omit<WikiPageSummary, "status">;

export interface WikiDeleteResponse {
  page: DeletedWikiPage;
  commit: string;
  withdrawn_review_ids: string[];
}

export async function getWikiDeleteImpact(
  pageId: string,
): Promise<WikiDeleteImpact> {
  return request<WikiDeleteImpact>(
    `/api/wiki/pages/${encodeURIComponent(pageId)}/delete-impact`,
  );
}

export async function deleteWikiPage(
  pageId: string,
): Promise<WikiDeleteResponse> {
  return request<WikiDeleteResponse>(
    `/api/wiki/pages/${encodeURIComponent(pageId)}`,
    { method: "DELETE" },
  );
}

export interface CreateWikiNoteInput {
  course: SourceCourse;
  title: string;
  body: string;
  tags: string[];
  concepts: string[];
}

export async function createWikiNote(
  input: CreateWikiNoteInput,
): Promise<WikiWriteResponse> {
  return request<WikiWriteResponse>("/api/wiki/notes", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export interface ConceptDraftInput {
  course: SourceCourse;
  topic: string;
  language?: "en" | "fr";
  exam_critical?: boolean;
}

export interface ConceptDraftResponse extends WikiWriteResponse {
  language: "en" | "fr";
  language_source: "request" | "ui";
  review_item: ReviewItem;
  evidence: WikiResolvedEvidence[];
}

export async function draftConceptPage(
  input: ConceptDraftInput,
): Promise<ConceptDraftResponse> {
  return request<ConceptDraftResponse>("/api/wiki/concepts/draft", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export interface UpdateWikiPageInput {
  title?: string;
  body?: string;
  tags?: string[];
  concepts?: string[];
}

export async function updateWikiPage(
  pageId: string,
  input: UpdateWikiPageInput,
): Promise<WikiWriteResponse> {
  return request<WikiWriteResponse>(
    `/api/wiki/pages/${encodeURIComponent(pageId)}`,
    { method: "PUT", body: JSON.stringify(input) },
  );
}

export async function approveWikiPage(
  pageId: string,
): Promise<WikiWriteResponse> {
  return request<WikiWriteResponse>(
    `/api/wiki/pages/${encodeURIComponent(pageId)}/approve`,
    { method: "POST" },
  );
}

export async function deprecateWikiPage(
  pageId: string,
): Promise<WikiWriteResponse> {
  return request<WikiWriteResponse>(
    `/api/wiki/pages/${encodeURIComponent(pageId)}/deprecate`,
    { method: "POST" },
  );
}

export async function revertWikiPage(
  pageId: string,
  commit: string,
): Promise<WikiWriteResponse> {
  return request<WikiWriteResponse>(
    `/api/wiki/pages/${encodeURIComponent(pageId)}/revert`,
    { method: "POST", body: JSON.stringify({ commit }) },
  );
}

export async function getWikiHistory(
  pageId: string,
): Promise<WikiHistoryResponse> {
  return request<WikiHistoryResponse>(
    `/api/wiki/pages/${encodeURIComponent(pageId)}/history`,
  );
}

export async function getWikiLint(): Promise<WikiLintReport> {
  return request<WikiLintReport>("/api/wiki/lint");
}

export type ReviewKind =
  | "wiki_page"
  | "quiz_item"
  | "short_answer_grade"
  | "exam_simulation";
export type ReviewTier = "normal" | "exam-critical";
export type ReviewStatus =
  | "pending"
  | "approved"
  | "rejected"
  | "changes_requested"
  | "withdrawn";
export type ReviewDecision = "approved" | "rejected" | "changes_requested";

export interface ReviewContent {
  title?: string;
  body?: string;
  tags?: string[];
  concepts?: string[];
  sources?: WikiEvidence[];
  status?: WikiStatus;
  path?: string;
  [key: string]: unknown;
}

export interface ShortAnswerReviewProposal {
  quiz_id?: string;
  quiz_title?: string;
  attempt_id?: string;
  item_id?: string;
  position?: number;
  prompt?: string;
  answer?: string;
  reference_answer?: string;
  rubric?: QuizRubricCriterion[];
  difficulty?: QuizDifficulty;
  concept_ids?: string[];
  language?: "en" | "fr";
  model?: string;
  score?: number;
  confidence?: number;
  threshold?: number;
  feedback?: string;
  criteria?: QuizJudgeCriterion[];
  citations?: WikiResolvedEvidence[];
}

export interface ReviewDiffLine {
  kind: "equal" | "added" | "removed";
  text: string;
  old_line: number | null;
  new_line: number | null;
}

export interface ReviewEvidenceSource {
  source_id: string;
  page: number | null;
  resolved: boolean;
  kind: SourceKind | null;
  title: string | null;
  citation_anchor: string | null;
}

export interface ReviewEvidenceSummary {
  required: boolean;
  satisfied: boolean;
  requires_official: boolean;
  official_external: number;
  resolved: number;
  clean: number;
  broken: number;
  total: number;
  block_reason: string | null;
  block_message: string | null;
  sources: ReviewEvidenceSource[];
}

export interface ReviewAuditEntry {
  actor: string;
  action: string;
  details: Record<string, unknown>;
  created_at: string | null;
}

export interface ReviewItemSummary {
  id: string;
  kind: ReviewKind;
  target_id: string;
  course: SourceCourse;
  tier: ReviewTier;
  status: ReviewStatus;
  title: string;
  requester: string;
  assignee: string | null;
  decision: ReviewDecision | null;
  decided_by: string | null;
  decided_at: string | null;
  reason: string | null;
  created_at: string | null;
  updated_at: string | null;
  proposal: Record<string, unknown>;
}

export interface ReviewItem extends ReviewItemSummary {
  current: ReviewContent | null;
  proposed: ReviewContent | null;
  diff: ReviewDiffLine[];
  evidence: ReviewEvidenceSummary;
  audit: ReviewAuditEntry[];
  commit?: string | null;
}

export interface ReviewListInput {
  kind?: ReviewKind | "all";
  tier?: ReviewTier | "all";
  status?: ReviewStatus | "all";
  course?: SourceCourse | "all";
  limit?: number;
}

export interface ReviewListResponse {
  items: ReviewItemSummary[];
}

export interface ReviewItemResponse {
  item: ReviewItem;
}

export interface ReviewSubmitInput {
  kind: ReviewKind;
  target_id: string;
  tier?: ReviewTier;
  title?: string;
  course?: SourceCourse;
  assignee?: string;
  reason?: string;
  proposal?: Record<string, unknown>;
}

export async function listReviewItems(
  input: ReviewListInput = {},
): Promise<ReviewListResponse> {
  const params = new URLSearchParams();
  if (input.kind && input.kind !== "all") {
    params.set("kind", input.kind);
  }
  if (input.tier && input.tier !== "all") {
    params.set("tier", input.tier);
  }
  if (input.status && input.status !== "all") {
    params.set("status", input.status);
  }
  if (input.course && input.course !== "all") {
    params.set("course", input.course);
  }
  if (input.limit) {
    params.set("limit", String(input.limit));
  }
  const query = params.toString();
  return request<ReviewListResponse>(
    `/api/review/items${query ? `?${query}` : ""}`,
  );
}

export async function getReviewItem(
  itemId: string,
): Promise<ReviewItemResponse> {
  return request<ReviewItemResponse>(
    `/api/review/items/${encodeURIComponent(itemId)}`,
  );
}

export async function submitReviewItem(
  input: ReviewSubmitInput,
): Promise<ReviewItemResponse> {
  return request<ReviewItemResponse>("/api/review/items", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function decideReviewItem(
  itemId: string,
  decision: ReviewDecision,
  reason?: string,
): Promise<ReviewItemResponse> {
  return request<ReviewItemResponse>(
    `/api/review/items/${encodeURIComponent(itemId)}/decide`,
    {
      method: "POST",
      body: JSON.stringify({ decision, reason: reason || null }),
    },
  );
}

export async function seedReviewItem(): Promise<ReviewItemResponse> {
  return request<ReviewItemResponse>("/api/review/seed", {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export interface PendingReviewCountResponse {
  pending_count: number;
}

export async function getPendingReviewCount(): Promise<PendingReviewCountResponse> {
  return request<PendingReviewCountResponse>("/api/review/pending-count");
}

export type QuizDifficulty = "easy" | "medium" | "hard";

export interface QuizRubricCriterion {
  id: string;
  criterion: string;
  description: string;
  weight: number;
}

export interface QuizJudgeCriterion {
  criterion_id: string;
  criterion: string;
  description: string;
  weight: number;
  points: number;
  feedback: string;
  evidence_ids: string[];
  citations: WikiResolvedEvidence[];
}
