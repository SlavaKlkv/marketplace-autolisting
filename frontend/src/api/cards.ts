import { request, uploadBinary } from './http';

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
  content_url?: string | null;
}

export interface Clarification {
  id: string;
  question_id: string;
  question_version: number;
  scope_type: string;
  target_field: string | null;
  reason: string | null;
  question_text: string;
  question_params?: Record<string, unknown>;
  is_blocking: boolean;
  answer_options: Array<string | { label: string; action?: string; product_id?: string }>;
  answer_text: string | null;
  status: string;
}

export interface ReadinessReport {
  ready: boolean;
  checks: { code: string; ok: boolean; message: string; params?: Record<string, unknown> }[];
}

export interface CardSourceLocation {
  locator: string;
  page_number: number | null;
  sheet_name: string | null;
  preview_url: string | null;
}

export interface CardSource {
  document_id: string;
  filename: string;
  source_format: string | null;
  mime_type: string | null;
  extraction_routes: string[];
  total_pages: number;
  locations: CardSourceLocation[];
  preview_url: string | null;
  file_url?: string | null;
  can_preview: boolean;
}

export interface CardDetail extends CardSummary {
  payload: Record<string, unknown>;
  field_origins: Record<string, string>;
  locales: CardLocale[];
  review_items: FieldReviewItem[];
  media: CardMedia[];
  sources?: CardSource[];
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

export interface CardVersion {
  from_version: number | null;
  to_version: number;
  change_source: string;
  from_fingerprint: string | null;
  to_fingerprint: string;
  created_at: string;
}

export interface FxRefreshResponse {
  snapshot_fingerprint: string;
  rates: Record<string, string>;
  new_versions: number;
  unchanged: number;
}

export const fetchCards = (jobId: string) =>
  request<CardSummary[]>(`/api/v1/cards?job_id=${encodeURIComponent(jobId)}`);

export const fetchCard = (cardId: string, version?: number) => {
  const query = version !== undefined ? `?version=${encodeURIComponent(String(version))}` : '';
  return request<CardDetail>(`/api/v1/cards/${cardId}${query}`);
};

export const reviewCard = (
  cardId: string,
  body: VersionGuard & {
    decision: 'APPROVED' | 'REJECTED';
    reviewer?: string;
    comment?: string;
    locale?: CardLocaleCode;
  },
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
  body: {
    expected_version: number;
    expected_fingerprint: string;
    fields?: Record<string, unknown>;
    locale_edits?: Partial<Record<CardLocaleCode, { title?: string; description?: string }>>;
    price?: { amount: string; currency: string };
    clear_price?: boolean;
    category?: { code: string; path: string };
    media?: { primary: string | null; excluded: string[] };
  },
) => request<EditResult>(`/api/v1/cards/${cardId}`, { method: 'PATCH', body });

export const uploadCardMedia = (cardId: string, file: File) =>
  uploadBinary<CardMedia>(
    `/api/v1/cards/${cardId}/media?filename=${encodeURIComponent(file.name)}`,
    file,
    file.type || 'application/octet-stream',
  );

export const deleteCardMedia = (cardId: string, mediaId: string) =>
  request<{ deleted: boolean; card: CardSummary }>(`/api/v1/cards/${cardId}/media/${mediaId}`, {
    method: 'DELETE',
  });

export const moveCardMedia = (cardId: string, mediaId: string, targetCardId: string) =>
  request<{ card_id: string }>(`/api/v1/cards/${cardId}/media/${mediaId}/move`, {
    method: 'POST',
    body: { target_card_id: targetCardId },
  });

export const mergeCards = (cardId: string, targetCardId: string) =>
  request<{ card_id: string }>(`/api/v1/cards/${cardId}/merge`, {
    method: 'POST',
    body: { target_card_id: targetCardId },
  });

export type RegeneratableCardField = 'title' | 'short_description' | 'description' | 'bullets';

export const ALL_REGENERATABLE_CARD_FIELDS: readonly RegeneratableCardField[] = [
  'title',
  'short_description',
  'description',
  'bullets',
];

export const regenerateCard = (
  cardId: string,
  body: {
    expected_version: number;
    expected_fingerprint: string;
    fields: RegeneratableCardField[];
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

export const fetchCardVersions = (cardId: string) =>
  request<CardVersion[]>(`/api/v1/cards/${cardId}/versions`);

export const restoreCardVersion = (
  cardId: string,
  sourceVersion: number,
  body: {
    expected_version: number;
    expected_fingerprint: string;
    fields?: string[];
    locale?: CardLocaleCode;
  },
) =>
  request<EditResult>(`/api/v1/cards/${cardId}/versions/${sourceVersion}/restore`, {
    method: 'POST',
    body,
  });

export const ensureCardLocale = (cardId: string, locale: CardLocaleCode) =>
  request<CardDetail>(`/api/v1/cards/${cardId}/locales/${encodeURIComponent(locale)}`, {
    method: 'POST',
  });

export interface FxRatesResponse {
  base: string;
  source: string;
  rates: Record<string, string>;
}

export const refreshJobFxSnapshot = (jobId: string) =>
  request<FxRefreshResponse>(`/api/v1/cards/jobs/${jobId}/fx-snapshot`, { method: 'POST' });

export const fetchFxRates = (base: string, targets?: string[]) => {
  const query = new URLSearchParams({ base });
  if (targets && targets.length > 0) {
    query.set('targets', targets.join(','));
  }
  return request<FxRatesResponse>(`/api/v1/cards/fx-rates?${query.toString()}`);
};
