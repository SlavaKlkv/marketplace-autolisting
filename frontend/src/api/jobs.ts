import { request } from './http';

export interface JobPayload {
  id: string;
  workflow_status: string;
  processing_outcome: string;
  task_description: string | null;
  task_instructions: string | null;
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
  ai_provider_rounds?: number;
  cards_expected?: number;
  current_stage?: string | null;
  files_done?: number;
  files_total?: number;
  file_round?: number;
  max_file_rounds?: number;
  retry_files_done?: number;
  retry_files_total?: number;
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

export const createJob = (body: {
  task_description?: string;
  task_instructions?: string;
  expected_files?: number;
}) => request<JobPayload>('/api/v1/jobs', { method: 'POST', body });

const JOB_CONTROL_TIMEOUT_MS = 8_000;

export const pauseJob = (jobId: string) =>
  request<JobPayload>(`/api/v1/jobs/${jobId}/pause`, {
    method: 'POST',
    timeoutMs: JOB_CONTROL_TIMEOUT_MS,
  });

export const resumeJob = (jobId: string) =>
  request<JobPayload>(`/api/v1/jobs/${jobId}/resume`, {
    method: 'POST',
    timeoutMs: JOB_CONTROL_TIMEOUT_MS,
  });

export const stopJob = (jobId: string) =>
  request<JobPayload>(`/api/v1/jobs/${jobId}/stop`, {
    method: 'POST',
    timeoutMs: JOB_CONTROL_TIMEOUT_MS,
  });

export const cancelJob = (jobId: string) =>
  request<JobPayload>(`/api/v1/jobs/${jobId}/cancel`, {
    method: 'POST',
    timeoutMs: JOB_CONTROL_TIMEOUT_MS,
  });

export const skipFileRetries = (jobId: string) =>
  request<JobPayload>(`/api/v1/jobs/${jobId}/skip-file-retries`, { method: 'POST' });

export const confirmJobUploads = (jobId: string) =>
  request<JobPayload>(`/api/v1/jobs/${jobId}/confirm-uploads`, { method: 'POST' });

export const decideAIFallback = (jobId: string, decision: 'retry_ai' | 'deterministic') =>
  request<JobPayload>(`/api/v1/jobs/${jobId}/ai-decision`, {
    method: 'POST',
    body: { decision },
  });

export const fetchJobProgress = (jobId: string) =>
  request<JobProgress>(`/api/v1/jobs/${jobId}/progress`);

export const fetchQualityReport = (jobId: string) =>
  request<QualityReport>(`/api/v1/jobs/${jobId}/quality-report`);

export const updateJobInstructions = (jobId: string, taskInstructions: string) =>
  request<JobPayload>(`/api/v1/jobs/${jobId}/instructions`, {
    method: 'PATCH',
    body: { task_instructions: taskInstructions },
  });
