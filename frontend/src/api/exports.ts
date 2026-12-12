import { request } from './http';

export interface ExportCreateRequest {
  job_id: string;
  mapping_code?: string;
  locale?: string | null;
  currency_code?: string | null;
  approved_only?: boolean;
}

export interface ExportArtifact {
  id: string;
  processing_job_id: string;
  template_code: string;
  template_version: string | null;
  template_fingerprint: string | null;
  format: string;
  storage_key: string;
  content_sha256: string;
  locale: string | null;
  currency_code: string | null;
  metadata: Record<string, unknown>;
  created_at: string | null;
  reused: boolean;
}

export interface ExportCreateResponse {
  job_id: string;
  artifacts: ExportArtifact[];
  reused: boolean;
}

export interface ExportDownloadResponse {
  artifact_id: string;
  format: string;
  content_sha256: string;
  download_url: string;
}

export const createExport = (body: ExportCreateRequest) =>
  request<ExportCreateResponse>('/api/v1/exports', { method: 'POST', body });

export const fetchExports = (jobId: string) =>
  request<ExportArtifact[]>(`/api/v1/exports?job_id=${encodeURIComponent(jobId)}`);

export const getExportDownloadUrl = (artifactId: string) =>
  request<ExportDownloadResponse>(`/api/v1/exports/${artifactId}/download`);
