import { request } from './http';

export interface SystemLimits {
  max_file_size_mib: number;
  max_task_size_gib: number;
  max_files_per_task: number;
  max_pdf_pages: number;
  multipart_threshold_mib: number;
}

export interface CurrencyMeta {
  code: string;
  minor_units: number;
}

export interface MetaPayload {
  app_name: string;
  environment: 'dev' | 'test' | 'prod';
  api_version: string;
  default_ui_locale: string;
  supported_locales: string[];
  supported_formats: string[];
  limits: SystemLimits;
  currencies?: CurrencyMeta[];
  locale_currencies?: Record<string, string>;
  external_search_enabled: boolean;
  ai_attribute_generation_enabled: boolean;
  ai_access_required?: boolean;
  ai_access_authorized?: boolean;
}

export const fetchMeta = () => request<MetaPayload>('/api/v1/meta');
