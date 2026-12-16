import { request } from './http';

export interface PreflightIssue {
  code: string;
  severity: 'error' | 'warning';
  field: string | null;
  message: string;
}

export interface PreflightHealthSummary {
  status: 'ok' | 'warning' | 'error';
  issues: PreflightIssue[];
}

export interface FieldDiff {
  field: string;
  before: unknown;
  after: unknown;
}

export interface CardBulkPreviewItem {
  card_id: string;
  current_etag: string;
  diffs: FieldDiff[];
  preflight: PreflightHealthSummary;
}

export interface BulkPreviewResult {
  items: CardBulkPreviewItem[];
  expected_versions: Record<string, string>;
  has_blocking_errors: boolean;
}

export interface BulkApplyResponse {
  applied_card_ids: string[];
}

export interface AdminDiagnosticsComponent {
  status: string;
  detail: string;
}

export interface AdminDiagnosticsReport {
  generated_at: string;
  status: string;
  environment: string;
  components: Record<string, AdminDiagnosticsComponent>;
  config: Record<string, unknown>;
}

export function previewBulkCards(
  patches: Record<string, Record<string, unknown>>,
  requireImages = false,
): Promise<BulkPreviewResult> {
  return request<BulkPreviewResult>('/api/v1/cards/bulk/preview', {
    method: 'POST',
    body: { patches, require_images: requireImages },
  });
}

export function applyBulkCards(
  patches: Record<string, Record<string, unknown>>,
  expectedVersions: Record<string, string>,
  actor = 'operator',
): Promise<BulkApplyResponse> {
  return request<BulkApplyResponse>('/api/v1/cards/bulk/apply', {
    method: 'POST',
    body: {
      patches,
      expected_versions: expectedVersions,
      actor,
    },
  });
}

export function getCardPreflight(
  cardId: string,
  requireImages = true,
): Promise<PreflightHealthSummary> {
  return request<PreflightHealthSummary>(
    `/api/v1/cards/${encodeURIComponent(cardId)}/preflight?require_images=${String(requireImages)}`,
  );
}

export function getAdminDiagnostics(): Promise<AdminDiagnosticsReport> {
  return request<AdminDiagnosticsReport>('/api/v1/admin/diagnostics');
}
