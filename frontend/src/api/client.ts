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
