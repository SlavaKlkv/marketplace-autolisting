import { request } from './http';

export interface AdminJobRow {
  id: string;
  workflow_status: string;
  processing_outcome: string;
  external_user_id: string | null;
  error_summary: string | null;
  created_at: string | null;
  updated_at: string | null;
  archived_at?: string | null;
}

export interface AdminJobPage {
  items: AdminJobRow[];
  total: number;
}

export type AdminJobsArchivedMode = 'exclude' | 'only' | 'all';
export type AdminJobsSortField =
  'created_at' | 'updated_at' | 'archived_at' | 'workflow_status' | 'processing_outcome';
export type AdminJobsSortOrder = 'asc' | 'desc';

export interface AdminJobsQuery {
  limit?: number;
  offset?: number;
  workflow_status?: string;
  processing_outcome?: string;
  archived?: AdminJobsArchivedMode;
  sort?: AdminJobsSortField;
  order?: AdminJobsSortOrder;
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

export interface AdminAIModelUsage {
  provider: string;
  model_id: string;
  calls: number;
  input_tokens: number;
  output_tokens: number;
  is_paid: boolean;
  cost_amount: string | null;
  cost_estimated: boolean;
  currency_code: string;
}

export interface AdminJobDetail {
  job: AdminJobRow;
  task_description: string | null;
  counts: Record<string, number>;
  ai_usage_calls: number;
  ai_models?: AdminAIModelUsage[];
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
  actor?: string;
}

export const fetchAdminJobs = (auth: AdminAuth = {}, query: AdminJobsQuery = {}) => {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== '') {
      params.set(key, String(value));
    }
  }
  const suffix = params.toString();
  return request<AdminJobPage>(`/api/v1/admin/jobs${suffix ? `?${suffix}` : ''}`, {
    adminActor: auth.actor,
  });
};

export const restoreAdminJob = (jobId: string, auth: AdminAuth = {}) =>
  request<AdminJobRow>(`/api/v1/admin/jobs/${jobId}/restore`, {
    method: 'POST',
    adminActor: auth.actor,
  });

export const fetchAdminJob = (jobId: string, auth: AdminAuth = {}) =>
  request<AdminJobDetail>(`/api/v1/admin/jobs/${jobId}`, {
    adminActor: auth.actor,
  });

export const fetchAdminEvidence = (jobId: string, auth: AdminAuth = {}) =>
  request<AdminEvidence[]>(`/api/v1/admin/jobs/${jobId}/evidence`, {
    adminActor: auth.actor,
  });

export const fetchAdminPrices = (jobId: string, auth: AdminAuth = {}) =>
  request<AdminPrice[]>(`/api/v1/admin/jobs/${jobId}/prices`, {
    adminActor: auth.actor,
  });

export const fetchAdminPages = (jobId: string, auth: AdminAuth = {}) =>
  request<AdminPageRow[]>(`/api/v1/admin/jobs/${jobId}/pages`, {
    adminActor: auth.actor,
  });

export const fetchAdminBlocks = (jobId: string, auth: AdminAuth = {}) =>
  request<AdminBlock[]>(`/api/v1/admin/jobs/${jobId}/blocks`, {
    adminActor: auth.actor,
  });

export const restartFailedScope = (
  jobId: string,
  body: { scope: 'failed' | 'stage' | 'page' | 'document'; stage_run_id?: string },
  auth: AdminAuth = {},
) =>
  request<{ restarted: { id: string; stage_name: string; attempt: number }[] }>(
    `/api/v1/admin/jobs/${jobId}/restart`,
    { method: 'POST', body, adminActor: auth.actor },
  );
