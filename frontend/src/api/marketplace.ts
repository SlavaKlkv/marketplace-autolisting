import { request } from './http';

export interface EbayStatus {
  environment: string;
  host: string;
  marketplace_id: string;
  application_credentials: boolean;
  user_authorization: boolean;
  connected: boolean;
}

export type EbayPublicationStatus =
  'NOT_SUBMITTED' | 'SUBMITTED' | 'PUBLISHED' | 'UNCONFIRMED' | 'FAILED';

export interface EbayReadinessIssue {
  code: string;
  severity: 'BLOCKING' | 'WARNING';
  message: string;
  field: string | null;
}

export interface EbayReadinessReport {
  ready: boolean;
  issues: EbayReadinessIssue[];
  computed_fingerprint: string | null;
  checked_remote: boolean;
}

export interface CardPublicationSummary {
  card_id: string;
  title: string | null;
  status: EbayPublicationStatus;
  confirmed_via_readback: boolean;
  listing_id: string | null;
  listing_url: string | null;
  offer_id: string | null;
  sku: string | null;
  marketplace_id: string;
  error_code: string | null;
  error_message: string | null;
  issues: EbayReadinessIssue[];
  warnings: string[];
  updated_at: string | null;
}

export interface BulkPublishResponse {
  total: number;
  published: number;
  unconfirmed: number;
  failed: number;
  results: CardPublicationSummary[];
}

export function getEbayStatus(): Promise<EbayStatus> {
  return request<EbayStatus>('/api/v1/marketplace/ebay/status');
}

export function getEbayConsentUrl(): Promise<{ url: string; state: string }> {
  return request<{ url: string; state: string }>('/api/v1/marketplace/ebay/consent-url');
}

export function getJobEbayPublications(jobId: string): Promise<CardPublicationSummary[]> {
  return request<CardPublicationSummary[]>(`/api/v1/marketplace/ebay/jobs/${jobId}/publications`);
}

export function checkCardEbayReadiness(cardId: string): Promise<EbayReadinessReport> {
  return request<EbayReadinessReport>(`/api/v1/marketplace/ebay/cards/${cardId}/readiness`, {
    method: 'POST',
  });
}

export function publishCardToEbay(cardId: string): Promise<CardPublicationSummary> {
  return request<CardPublicationSummary>(`/api/v1/marketplace/ebay/cards/${cardId}/publish`, {
    method: 'POST',
  });
}

export function publishCardsBulkToEbay(cardIds: string[]): Promise<BulkPublishResponse> {
  return request<BulkPublishResponse>('/api/v1/marketplace/ebay/cards/publish-bulk', {
    method: 'POST',
    body: { card_ids: cardIds },
  });
}

export function refreshCardEbayPublication(cardId: string): Promise<CardPublicationSummary> {
  return request<CardPublicationSummary>(`/api/v1/marketplace/ebay/cards/${cardId}/refresh`, {
    method: 'POST',
  });
}
