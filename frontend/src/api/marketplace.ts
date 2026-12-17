import { request } from './http';

export interface MarketplaceStatus {
  provider: string;
  store_url: string;
  admin_url: string;
  currency: string;
  credentials: boolean;
  connected: boolean;
}

export type MarketplacePublicationStatus =
  'NOT_SUBMITTED' | 'SUBMITTED' | 'PUBLISHED' | 'UNCONFIRMED' | 'FAILED';

export interface MarketplaceReadinessIssue {
  code: string;
  severity: 'BLOCKING' | 'WARNING';
  message: string;
  field: string | null;
  params?: Record<string, unknown>;
}

export interface MarketplaceReadinessReport {
  ready: boolean;
  issues: MarketplaceReadinessIssue[];
  computed_fingerprint: string | null;
  checked_remote: boolean;
}

export interface CardPublicationSummary {
  card_id: string;
  title: string | null;
  status: MarketplacePublicationStatus;
  confirmed_via_readback: boolean;
  listing_id: string | null;
  listing_url: string | null;
  admin_url: string | null;
  sku: string | null;
  marketplace_id: string;
  error_code: string | null;
  error_message: string | null;
  issues: MarketplaceReadinessIssue[];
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

export function getMarketplaceStatus(): Promise<MarketplaceStatus> {
  return request<MarketplaceStatus>('/api/v1/marketplace/woocommerce/status');
}

export function getJobPublications(jobId: string): Promise<CardPublicationSummary[]> {
  return request<CardPublicationSummary[]>(
    `/api/v1/marketplace/woocommerce/jobs/${jobId}/publications`,
  );
}

export function checkCardReadiness(cardId: string): Promise<MarketplaceReadinessReport> {
  return request<MarketplaceReadinessReport>(
    `/api/v1/marketplace/woocommerce/cards/${cardId}/readiness`,
    {
      method: 'POST',
    },
  );
}

export function publishCard(cardId: string): Promise<CardPublicationSummary> {
  return request<CardPublicationSummary>(
    `/api/v1/marketplace/woocommerce/cards/${cardId}/publish`,
    {
      method: 'POST',
    },
  );
}

export function publishCardsBulk(cardIds: string[]): Promise<BulkPublishResponse> {
  return request<BulkPublishResponse>('/api/v1/marketplace/woocommerce/cards/publish-bulk', {
    method: 'POST',
    body: { card_ids: cardIds },
  });
}

export function refreshCardPublication(cardId: string): Promise<CardPublicationSummary> {
  return request<CardPublicationSummary>(
    `/api/v1/marketplace/woocommerce/cards/${cardId}/refresh`,
    {
      method: 'POST',
    },
  );
}
