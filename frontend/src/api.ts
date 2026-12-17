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
  | "superseded"
  | "archived";

export type SourceCourse =
  | "ada"
  | "euler"
  | "turing"
  | "codd"
  | "shannon"
  | "berners";

export type SourceKind = "slides" | "td" | "exam" | "external" | "notes";
export type SourceFormat = "pdf" | "docx" | "pptx" | "image" | "other";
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
  archived_at: string | null;
  job: SourceJob | null;
  pages?: SourcePage[];
}

export interface SourceList {
  items: Source[];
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
  | "archived"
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
  status: SourceStatus | "duplicate" | "skipped";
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

export async function listSources(includeArchived = false): Promise<SourceList> {
  const query = includeArchived ? "?include_archived=true" : "";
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

export async function archiveSource(sourceId: string): Promise<Source> {
  return request<Source>(`/api/sources/${sourceId}/archive`, {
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

export type WikiPageType =
  | "concept"
  | "source"
  | "synthesis"
  | "report"
  | "note";
export type WikiOrigin = "official" | "external" | "student" | "ai" | "mixed";
export type WikiStatus = "draft" | "approved" | "deprecated";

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
  frontmatter: Record<string, unknown>;
  reviewed_by: string | null;
  reviewed_at: string | null;
  sources: WikiEvidence[];
  concepts: string[];
  tags: string[];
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
  | "changes_requested";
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

export type QuizMode =
  | "multiple_choice"
  | "numeric"
  | "short_answer"
  | "code";
export type QuizStatus =
  | "generating"
  | "approved"
  | "pending_review"
  | "failed";
export type QuizDifficulty = "easy" | "medium" | "hard";
export type QuizItemStatus = "approved" | "pending_review" | "rejected";

export interface QuizChoice {
  id: string;
  text: string;
}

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

export type QuizJudgeReviewStatus =
  | "pending"
  | "approved"
  | "rejected"
  | "changes_requested"
  | "not_required";

export interface QuizJudgeAssessment {
  model: string;
  language: "en" | "fr";
  score: number;
  confidence: number;
  threshold: number;
  high_confidence: boolean;
  feedback: string;
  criteria: QuizJudgeCriterion[];
  review_status: QuizJudgeReviewStatus;
  review_item_id?: string;
  reviewed_by?: string;
  reviewed_at?: string;
  mastery_applied?: boolean;
}

export interface QuizAnswerKey {
  choice_id?: string;
  value?: number;
  tolerance?: number;
  reference_answer?: string;
  rubric?: QuizRubricCriterion[];
  exercise_id?: string;
  function_name?: string;
  starter_code?: string;
}

export type QuizSandboxStatus =
  | "passed"
  | "failed"
  | "timeout"
  | "violation"
  | "syntax_error"
  | "error";

export interface QuizSandboxResult {
  status: QuizSandboxStatus;
  feedback: string;
  feedback_code?: string;
  tests_passed: number;
  tests_failed: number;
  duration_ms: number;
}

export interface QuizValidationIssue {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

export interface QuizErrorSummary {
  code: string | null;
  message: string | null;
  attempts: number | null;
}

export interface QuizErrorDetail {
  code?: string;
  message?: string;
  attempts?: number;
  validation_errors?: QuizValidationIssue[];
  raw_attempts?: { attempt: number; content: string }[];
  failed_at?: string;
}

export interface QuizProvenance {
  model?: string;
  requested_at?: string;
  mode?: QuizMode;
  requested_count?: number;
  requested_difficulty?: QuizDifficulty | null;
  language?: "en" | "fr";
  language_source?: "request" | "ui";
  status?: string;
  generated_at?: string;
  failed_at?: string;
  attempts?: number;
  evidence_count?: number;
  used_evidence_ids?: string[];
  wiki_page_ids?: string[];
  error_code?: string;
  [key: string]: unknown;
}

export interface QuizSummary {
  id: string;
  course: SourceCourse;
  title: string;
  mode: QuizMode;
  status: QuizStatus;
  tier: ReviewTier;
  difficulty: QuizDifficulty | "mixed";
  language: "en" | "fr";
  language_source: "request" | "ui";
  ai_generated: boolean;
  origin: WikiOrigin;
  concept_ids: string[];
  item_count: number;
  citation_count: number;
  provenance: QuizProvenance;
  error: QuizErrorSummary | null;
  created_by: string;
  created_at: string | null;
  updated_at: string | null;
}

export interface QuizItem {
  id: string;
  position: number;
  mode: QuizMode;
  prompt: string;
  choices: QuizChoice[];
  answer_key: QuizAnswerKey;
  starter_code: string;
  rationale: string;
  difficulty: QuizDifficulty;
  concept_ids: string[];
  status: QuizItemStatus;
  ai_generated: boolean;
  citations: WikiResolvedEvidence[];
  created_at: string | null;
  updated_at: string | null;
}

export interface Quiz extends QuizSummary {
  items: QuizItem[];
  error_detail: QuizErrorDetail | null;
}

export interface QuizListInput {
  course?: SourceCourse | "all";
  status?: QuizStatus | "all";
  limit?: number;
}

export interface QuizListResponse {
  items: QuizSummary[];
}

export interface QuizDetailResponse {
  quiz: Quiz;
}

export interface QuizGenerateInput {
  course: SourceCourse;
  concept_ids: string[];
  mode: QuizMode;
  count: number;
  difficulty?: QuizDifficulty;
  language?: "en" | "fr";
  exam_critical?: boolean;
}

export interface QuizGenerateResponse {
  quiz: Quiz;
  review_items: ReviewItemSummary[];
  language: "en" | "fr";
  language_source: "request" | "ui";
}

export interface QuizAttemptAnswerInput {
  item_id: string;
  choice_id?: string;
  value?: string;
}

export interface QuizAttemptInput {
  answers: QuizAttemptAnswerInput[];
  duration_seconds: number;
}

export interface QuizAttemptFeedback {
  item_id: string;
  position: number;
  mode: QuizMode;
  prompt: string;
  difficulty: QuizDifficulty;
  concept_ids: string[];
  response: {
    choice_id?: string;
    choice_text?: string;
    value?: number | string;
    raw?: string;
  };
  answer_key: {
    choice_id?: string;
    choice_text?: string;
    value?: number;
    tolerance?: number;
    reference_answer?: string;
    rubric?: QuizRubricCriterion[];
  };
  is_correct: boolean;
  score: number;
  rationale: string;
  citations: WikiResolvedEvidence[];
  judge?: QuizJudgeAssessment;
  sandbox?: QuizSandboxResult;
}

export interface QuizAttempt {
  id: string;
  quiz_id: string;
  course: SourceCourse;
  quiz_title: string;
  mode: QuizMode;
  score: number;
  correct_count: number;
  item_count: number;
  duration_seconds: number;
  item_ids: string[];
  concept_ids: string[];
  answers: QuizAttemptFeedback[];
  ai_generated: boolean;
  origin: WikiOrigin;
  tier: ReviewTier;
  difficulty: QuizDifficulty | "mixed";
  quiz_provenance: QuizProvenance;
  created_by: string;
  submitted_at: string;
  created_at: string;
}

export interface QuizAttemptResponse {
  attempt: QuizAttempt;
}

export interface QuizAttemptListResponse {
  items: QuizAttempt[];
}

export async function listQuizzes(
  input: QuizListInput = {},
): Promise<QuizListResponse> {
  const params = new URLSearchParams();
  if (input.course && input.course !== "all") {
    params.set("course", input.course);
  }
  if (input.status && input.status !== "all") {
    params.set("status", input.status);
  }
  if (input.limit) {
    params.set("limit", String(input.limit));
  }
  const query = params.toString();
  return request<QuizListResponse>(
    `/api/quizzes${query ? `?${query}` : ""}`,
  );
}

export async function getQuiz(quizId: string): Promise<QuizDetailResponse> {
  return request<QuizDetailResponse>(
    `/api/quizzes/${encodeURIComponent(quizId)}`,
  );
}

export async function generateQuiz(
  input: QuizGenerateInput,
): Promise<QuizGenerateResponse> {
  return request<QuizGenerateResponse>("/api/quizzes/generate", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function submitQuizAttempt(
  quizId: string,
  input: QuizAttemptInput,
): Promise<QuizAttemptResponse> {
  return request<QuizAttemptResponse>(
    `/api/quizzes/${encodeURIComponent(quizId)}/attempts`,
    {
      method: "POST",
      body: JSON.stringify(input),
    },
  );
}

export async function listQuizAttempts(
  quizId: string,
): Promise<QuizAttemptListResponse> {
  return request<QuizAttemptListResponse>(
    `/api/quizzes/${encodeURIComponent(quizId)}/attempts`,
  );
}

export type MasteryBand = "weak" | "developing" | "strong";
export type SuggestedReason =
  | "weak"
  | "unpracticed"
  | "developing"
  | "refresh";

export interface ConceptEstimate {
  concept_id: string;
  label: string;
  course: SourceCourse;
  alpha: number;
  beta: number;
  mastery: number;
  confidence: number;
  band: MasteryBand;
  last_evidence_at: string | null;
  attempt_count: number;
}

export interface ConceptEstimateWithPrerequisites extends ConceptEstimate {
  prerequisites: ConceptEstimate[];
}

export interface SuggestedConcept extends ConceptEstimateWithPrerequisites {
  reason: SuggestedReason;
}

export interface ProgressAttemptSummary {
  id: string;
  quiz_id: string;
  quiz_title: string;
  course: SourceCourse;
  score: number;
  correct_count: number;
  item_count: number;
  duration_seconds: number;
  concept_ids: string[];
  band: MasteryBand | null;
  submitted_at: string;
}

export interface ProgressOverview {
  course: SourceCourse | null;
  bands: { weak: number; strong: number };
  concepts: ConceptEstimateWithPrerequisites[];
  weak_concepts: ConceptEstimateWithPrerequisites[];
  recent_attempts: ProgressAttemptSummary[];
  suggested_next: SuggestedConcept | null;
}

export interface ProgressSupportingItem {
  item_id: string;
  prompt: string;
  difficulty: QuizDifficulty;
  is_correct: boolean;
  score: number;
  concept_ids: string[];
}

export interface ProgressSupportingAttempt extends ProgressAttemptSummary {
  items: ProgressSupportingItem[];
}

export interface ConceptProgress extends ConceptEstimate {
  prerequisites: ConceptEstimate[];
  prerequisite_of: ConceptEstimate[];
  supporting_attempts: ProgressSupportingAttempt[];
}

export interface ConceptProgressResponse {
  concept: ConceptProgress;
}

export async function getProgress(
  course?: SourceCourse | "all",
): Promise<ProgressOverview> {
  const params = new URLSearchParams();
  if (course && course !== "all") {
    params.set("course", course);
  }
  const query = params.toString();
  return request<ProgressOverview>(`/api/progress${query ? `?${query}` : ""}`);
}

export async function getConceptProgress(
  conceptId: string,
): Promise<ConceptProgressResponse> {
  return request<ConceptProgressResponse>(
    `/api/progress/concepts/${encodeURIComponent(conceptId)}`,
  );
}
