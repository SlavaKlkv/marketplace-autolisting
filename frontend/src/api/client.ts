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
