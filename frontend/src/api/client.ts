/** Типизированный HTTP-клиент для общего API Mini App и внутренней админ-панели. */

export interface SystemLimits {
  max_file_size_mib: number;
  max_task_size_gib: number;
  max_files_per_task: number;
  max_pdf_pages: number;
  multipart_threshold_mib: number;
}

export interface MetaPayload {
  app_name: string;
  environment: 'dev' | 'test' | 'prod';
  api_version: string;
  default_ui_locale: string;
  supported_locales: string[];
  supported_formats: string[];
  limits: SystemLimits;
  external_search_enabled: boolean;
  ai_attribute_generation_enabled: boolean;
}

export async function fetchMeta(): Promise<MetaPayload> {
  const response = await fetch('/api/v1/meta');
  if (!response.ok) {
    throw new Error(`Ошибка загрузки метаданных: ${response.status}`);
  }
  return (await response.json()) as MetaPayload;
}

export interface JobPayload {
  id: string;
  workflow_status: string;
  processing_outcome: string;
  task_description: string | null;
  task_instructions: string | null;
}

export async function createJob(body: {
  task_description?: string;
  task_instructions?: string;
}): Promise<JobPayload> {
  const response = await fetch('/api/v1/jobs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw new Error(`Ошибка создания задачи: ${response.status}`);
  }
  return (await response.json()) as JobPayload;
}

export interface UploadSessionPayload {
  upload_session_id: string;
  object_key: string;
  bucket: string;
  upload_url: string;
  headers: Record<string, string>;
  multipart: boolean;
  upload_id?: string | null;
}

export async function createUploadSession(body: {
  job_id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
}): Promise<UploadSessionPayload> {
  const response = await fetch('/api/v1/uploads/sessions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw new Error(`Ошибка сессии загрузки: ${response.status}`);
  }
  return (await response.json()) as UploadSessionPayload;
}

export async function completeUpload(body: {
  job_id: string;
  object_key: string;
  filename: string;
  declared_mime_type?: string;
  expected_size_bytes?: number;
}): Promise<{ source_document_id: string; scan_status: string }> {
  const response = await fetch('/api/v1/uploads/complete', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw new Error(`Ошибка подтверждения загрузки: ${response.status}`);
  }
  return (await response.json()) as { source_document_id: string; scan_status: string };
}

/* ------------------------------------------------------------------ Этап 5 */

/** Ошибка API с кодом из единого формата `{ error: { code, message } }` (например, `STALE_APPROVAL`). */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string | null;

  constructor(status: number, code: string | null, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT';
  body?: unknown;
  adminToken?: string;
  adminActor?: string;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {};
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (options.adminToken) {
    headers['X-Admin-Token'] = options.adminToken;
  }
  if (options.adminActor) {
    headers['X-Admin-Actor'] = options.adminActor;
  }
  const response = await fetch(path, {
    method: options.method ?? 'GET',
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });
  if (!response.ok) {
    let code: string | null = null;
    let message = `Ошибка запроса: ${response.status}`;
    try {
      const data = (await response.json()) as { error?: { code?: string; message?: string } };
      code = data.error?.code ?? null;
      message = data.error?.message ?? message;
    } catch {
      // тело ответа не JSON — остаётся сообщение по умолчанию
    }
    throw new ApiError(response.status, code, message);
  }
  return (await response.json()) as T;
}

export type CardLocaleCode = 'ru' | 'en' | 'zh-CN';

export interface CardSummary {
  card_id: string;
  version: number;
  fingerprint: string;
  approval_status: 'PENDING' | 'APPROVED' | 'REJECTED';
  processing_job_id: string;
  category_code: string | null;
  category_path: string | null;
  title: string | null;
  price: { amount: string; currency: string } | null;
}

export interface CardLocale {
  locale: CardLocaleCode;
  title: string | null;
  description: string | null;
  original_title: string | null;
  original_description: string | null;
  original_language: string | null;
  is_original: boolean;
  origin_label: string;
  fields: Record<string, unknown>;
}

export interface FieldReviewItem {
  id: string;
  target_field: string;
  status: string;
  reason: string | null;
  candidate_value: string | null;
  evidence_id: string | null;
  source_type: string | null;
  publisher_domain: string | null;
  canonical_url: string | null;
}

export interface CardMedia {
  id: string;
  storage_key: string;
  mime_type: string | null;
  width: number | null;
  height: number | null;
  is_exact_duplicate: boolean;
  is_primary: boolean;
  is_excluded: boolean;
}

export interface Clarification {
  id: string;
  question_id: string;
  question_version: number;
  scope_type: string;
  target_field: string | null;
  reason: string | null;
  question_text: string;
  is_blocking: boolean;
  answer_options: string[];
  answer_text: string | null;
  status: string;
}

export interface ReadinessReport {
  ready: boolean;
  checks: { code: string; ok: boolean; message: string }[];
}

export interface CardDetail extends CardSummary {
  payload: Record<string, unknown>;
  field_origins: Record<string, string>;
  locales: CardLocale[];
  review_items: FieldReviewItem[];
  media: CardMedia[];
  clarifications: Clarification[];
  readiness: ReadinessReport;
  approval_current: boolean;
}

export interface EditResult {
  created_new_version: boolean;
  card: CardSummary;
}

export interface VersionGuard {
  version: number;
  fingerprint: string;
}

export interface JobProgress {
  job_id: string;
  workflow_status: string;
  processing_outcome: string;
  stages_total: number;
  stages_succeeded: number;
  stages_failed: number;
  stages_running: number;
  percent: number;
  cards_total: number;
  cards_approved: number;
  open_clarifications: number;
  current_clarification_id: string | null;
  is_terminal: boolean;
}

export interface QualityReport {
  job_id: string;
  persisted: boolean;
  approved_cards_count: number;
  ai_cost_actual: string | null;
  ai_cost_estimated: string | null;
  ai_cost_unknown: boolean;
  ai_cost_currency: string;
  metrics: {
    coverage: Record<string, number | string | null>;
    conflicts: Record<string, number>;
    cards: Record<string, number>;
    ai: {
      input_tokens: number;
      output_tokens: number;
      cost_per_approved_card: { value: string | null; basis: string; currency: string };
    };
  };
}

export const fetchJobProgress = (jobId: string) =>
  request<JobProgress>(`/api/v1/jobs/${jobId}/progress`);

export const fetchQualityReport = (jobId: string) =>
  request<QualityReport>(`/api/v1/jobs/${jobId}/quality-report`);

export const fetchCards = (jobId: string) =>
  request<CardSummary[]>(`/api/v1/cards?job_id=${encodeURIComponent(jobId)}`);

export const fetchCard = (cardId: string) => request<CardDetail>(`/api/v1/cards/${cardId}`);

export const reviewCard = (
  cardId: string,
  body: VersionGuard & { decision: 'APPROVED' | 'REJECTED'; reviewer?: string; comment?: string },
) => request<CardSummary>(`/api/v1/cards/${cardId}/review`, { method: 'POST', body });

export const bulkReviewCards = (body: {
  decision: 'APPROVED' | 'REJECTED';
  items: (VersionGuard & { card_id: string })[];
}) =>
  request<{ card_id: string; ok: boolean; error_code: string | null }[]>(
    '/api/v1/cards/review/bulk',
    { method: 'POST', body },
  );

export const editCard = (
  cardId: string,
  body: VersionGuard extends infer G
    ? {
        expected_version: number;
        expected_fingerprint: string;
        fields?: Record<string, unknown>;
        media?: { primary: string | null; excluded: string[] };
      } & Partial<G>
    : never,
) => request<EditResult>(`/api/v1/cards/${cardId}`, { method: 'PATCH', body });

export const regenerateCard = (
  cardId: string,
  body: {
    expected_version: number;
    expected_fingerprint: string;
    fields: string[];
    locale?: CardLocaleCode;
  },
) => request<EditResult>(`/api/v1/cards/${cardId}/regenerate`, { method: 'POST', body });

export const decideFieldReview = (
  cardId: string,
  itemId: string,
  body: VersionGuard & { decision: 'ACCEPT' | 'REJECT' },
) =>
  request<EditResult>(`/api/v1/cards/${cardId}/field-reviews/${itemId}/decision`, {
    method: 'POST',
    body,
  });

export const acceptSuitableCandidates = (cardId: string, body: VersionGuard) =>
  request<{ accepted_item_ids: string[]; created_new_version: boolean; card: CardSummary }>(
    `/api/v1/cards/${cardId}/field-reviews/accept-suitable`,
    { method: 'POST', body },
  );

export const answerClarification = (
  questionId: string,
  body: { answer_text: string; question_version?: number },
) =>
  request<Clarification>(`/api/v1/cards/clarifications/${encodeURIComponent(questionId)}/answer`, {
    method: 'POST',
    body,
  });

export const sendUserRequest = (cardId: string, body: { text: string }) =>
  request<Clarification>(`/api/v1/cards/${cardId}/requests`, { method: 'POST', body });

/* Админ-панель */

export interface AdminJobRow {
  id: string;
  workflow_status: string;
  processing_outcome: string;
  external_user_id: string | null;
  error_summary: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface AdminStageRun {
  id: string;
  stage_name: string;
  status: string;
  attempt: number;
  source_document_id: string | null;
  page_id: string | null;
  cache_hit: boolean;
  error_code: string | null;
  error_message: string | null;
}

export interface AdminIssue {
  id: string;
  scope_type: string;
  severity: string;
  code: string;
  message: string;
  retryable: boolean;
}

export interface AdminJobDetail {
  job: AdminJobRow;
  task_description: string | null;
  counts: Record<string, number>;
  ai_usage_calls: number;
  stages: AdminStageRun[];
  issues: AdminIssue[];
}

export interface AdminEvidence {
  id: string;
  target_field: string;
  association_status: string;
  source_type: string;
  raw_value: string | null;
  normalized_candidate: string | null;
}

export interface AdminPrice {
  id: string;
  amount: string | null;
  currency_code: string | null;
  scope_confirmed: boolean;
  raw_text: string | null;
}

export interface AdminAuth {
  token?: string;
}

export const fetchAdminJobs = (auth: AdminAuth) =>
  request<AdminJobRow[]>('/api/v1/admin/jobs', { adminToken: auth.token });

export const fetchAdminJob = (jobId: string, auth: AdminAuth) =>
  request<AdminJobDetail>(`/api/v1/admin/jobs/${jobId}`, { adminToken: auth.token });

export const fetchAdminEvidence = (jobId: string, auth: AdminAuth) =>
  request<AdminEvidence[]>(`/api/v1/admin/jobs/${jobId}/evidence`, { adminToken: auth.token });

export const fetchAdminPrices = (jobId: string, auth: AdminAuth) =>
  request<AdminPrice[]>(`/api/v1/admin/jobs/${jobId}/prices`, { adminToken: auth.token });

export const restartFailedScope = (
  jobId: string,
  body: { scope: 'failed' | 'stage' | 'page' | 'document'; stage_run_id?: string },
  auth: AdminAuth,
) =>
  request<{ restarted: { id: string; stage_name: string; attempt: number }[] }>(
    `/api/v1/admin/jobs/${jobId}/restart`,
    { method: 'POST', body, adminToken: auth.token },
  );
