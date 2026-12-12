import { request } from './http';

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

export interface AdminPageRow {
  id: string;
  source_document_id: string;
  page_number: number;
  source_locator: string;
  page_role: string | null;
  processing_status: string;
}

export interface AdminBlock {
  id: string;
  source_document_id: string;
  page_id: string | null;
  block_family: string;
  block_type: string;
  source_locator: string;
  extraction_route: string | null;
  raw_content: string | null;
}

export interface AdminAuth {
  token?: string;
  actor?: string;
}

export const fetchAdminJobs = (auth: AdminAuth) =>
  request<AdminJobRow[]>('/api/v1/admin/jobs', {
    adminToken: auth.token,
    adminActor: auth.actor,
  });

export const fetchAdminJob = (jobId: string, auth: AdminAuth) =>
  request<AdminJobDetail>(`/api/v1/admin/jobs/${jobId}`, {
    adminToken: auth.token,
    adminActor: auth.actor,
  });

export const fetchAdminEvidence = (jobId: string, auth: AdminAuth) =>
  request<AdminEvidence[]>(`/api/v1/admin/jobs/${jobId}/evidence`, {
    adminToken: auth.token,
    adminActor: auth.actor,
  });

export const fetchAdminPrices = (jobId: string, auth: AdminAuth) =>
  request<AdminPrice[]>(`/api/v1/admin/jobs/${jobId}/prices`, {
    adminToken: auth.token,
    adminActor: auth.actor,
  });

export const fetchAdminPages = (jobId: string, auth: AdminAuth) =>
  request<AdminPageRow[]>(`/api/v1/admin/jobs/${jobId}/pages`, {
    adminToken: auth.token,
    adminActor: auth.actor,
  });

export const fetchAdminBlocks = (jobId: string, auth: AdminAuth) =>
  request<AdminBlock[]>(`/api/v1/admin/jobs/${jobId}/blocks`, {
    adminToken: auth.token,
    adminActor: auth.actor,
  });

export const restartFailedScope = (
  jobId: string,
  body: { scope: 'failed' | 'stage' | 'page' | 'document'; stage_run_id?: string },
  auth: AdminAuth,
) =>
  request<{ restarted: { id: string; stage_name: string; attempt: number }[] }>(
    `/api/v1/admin/jobs/${jobId}/restart`,
    { method: 'POST', body, adminToken: auth.token, adminActor: auth.actor },
  );
