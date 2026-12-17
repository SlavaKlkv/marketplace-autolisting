/** Общий HTTP-транспорт для JSON API (`/api/v1/...`). */
import i18n from '../i18n';

const AI_TOKEN_STORAGE_KEY = 'mpa_ai_token';

/** Возвращает сохранённый на устройстве токен доступа к AI-моделям. */
export function getStoredAiToken(): string {
  try {
    return window.localStorage.getItem(AI_TOKEN_STORAGE_KEY) ?? '';
  } catch {
    return '';
  }
}

/** Сохраняет или сбрасывает токен доступа к AI-моделям в `localStorage`. */
export function setStoredAiToken(token: string): void {
  try {
    const trimmed = token.trim();
    if (trimmed) {
      window.localStorage.setItem(AI_TOKEN_STORAGE_KEY, trimmed);
    } else {
      window.localStorage.removeItem(AI_TOKEN_STORAGE_KEY);
    }
  } catch {
    // недоступный localStorage (например, приватный режим WebView)
  }
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string | null;

  constructor(status: number, code: string | null, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}

export class UiError extends Error {
  constructor(
    readonly key: string,
    readonly options?: Record<string, string | number> | (() => Record<string, string | number>),
  ) {
    super(i18n.t(key, typeof options === 'function' ? options() : options));
    this.name = 'UiError';
  }
}

export function localizedApiErrorMessage(status: number, code: string | null): string {
  const codeKey = code ? `apiError_${code}` : '';
  const statusKey = `apiStatus_${status}`;
  const fallbackKey = i18n.exists(statusKey) ? statusKey : 'apiRequestFailed';
  return codeKey && i18n.exists(codeKey) ? i18n.t(codeKey) : i18n.t(fallbackKey);
}

export function localizedErrorMessage(error: unknown, fallbackKey = 'apiRequestFailed'): string {
  if (error instanceof UiError) {
    return i18n.t(error.key, typeof error.options === 'function' ? error.options() : error.options);
  }
  if (error instanceof ApiError) {
    return i18n.language === 'ru'
      ? error.message
      : localizedApiErrorMessage(error.status, error.code);
  }
  if (error instanceof Error && i18n.language === 'ru') {
    return error.message;
  }
  return i18n.t(fallbackKey);
}

interface JsonRequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  body?: unknown;
  adminToken?: string;
  adminActor?: string;
  /** Таймаут запроса в мс; по истечении — AbortError. */
  timeoutMs?: number;
  /** Внешний сигнал отмены (например, отмена загрузки пользователем). */
  signal?: AbortSignal;
}

async function parseApiError(response: Response): Promise<ApiError> {
  let code: string | null = null;
  let serverMessage: string | null = null;
  try {
    const data = (await response.json()) as { error?: { code?: string; message?: string } };
    code = data.error?.code ?? null;
    serverMessage = data.error?.message ?? null;
  } catch {
    // Тело ответа не JSON — ниже используется сообщение по HTTP-статусу.
  }
  const localizedMessage = localizedApiErrorMessage(response.status, code);
  const message = i18n.language === 'ru' && serverMessage ? serverMessage : localizedMessage;
  return new ApiError(response.status, code, message);
}

export async function request<T>(path: string, options: JsonRequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {};
  if (i18n.language) {
    headers['Accept-Language'] = i18n.language;
  }
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (options.adminToken) {
    headers['X-Admin-Token'] = options.adminToken;
  }
  if (options.adminActor) {
    headers['X-Admin-Actor'] = options.adminActor;
  }
  const aiToken = getStoredAiToken();
  if (aiToken) {
    headers['X-AI-Token'] = aiToken;
  }
  const controller = options.timeoutMs != null ? new AbortController() : null;
  const timer =
    controller && options.timeoutMs != null
      ? window.setTimeout(() => controller.abort(), options.timeoutMs)
      : null;
  const signal = combineSignals(options.signal, controller?.signal ?? null);
  try {
    const init: RequestInit = {
      method: options.method ?? 'GET',
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    };
    if (signal) {
      init.signal = signal;
    }
    const response = await fetch(path, init);
    if (!response.ok) {
      throw await parseApiError(response);
    }
    return (await response.json()) as T;
  } finally {
    if (timer != null) {
      window.clearTimeout(timer);
    }
  }
}

/** Объединяет внешний и внутренний (таймаут) сигналы отмены в один. */
function combineSignals(
  external: AbortSignal | undefined,
  internal: AbortSignal | null,
): AbortSignal | undefined {
  if (external && internal) {
    return AbortSignal.any ? AbortSignal.any([external, internal]) : external;
  }
  return external ?? internal ?? undefined;
}

/** Ошибка отмены запроса пользователем (не путать с сетевым обрывом и таймаутом). */
export class UploadAbortedError extends Error {
  constructor() {
    super('Upload aborted');
    this.name = 'UploadAbortedError';
  }
}

/** Истина, если ошибка — отмена по внешнему сигналу пользователя. */
export function isUploadAbortedError(error: unknown): error is UploadAbortedError {
  return error instanceof UploadAbortedError;
}

/** Бинарная POST-загрузка файла в API (например, фотография карточки). */
export async function uploadBinary<T>(path: string, body: Blob, contentType: string): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': contentType };
  if (i18n.language) {
    headers['Accept-Language'] = i18n.language;
  }
  const aiToken = getStoredAiToken();
  if (aiToken) {
    headers['X-AI-Token'] = aiToken;
  }
  const response = await fetch(path, {
    method: 'POST',
    headers,
    body,
  });
  if (!response.ok) {
    throw await parseApiError(response);
  }
  return (await response.json()) as T;
}

/** Перенаправляет локальный S3 presigned URL на dev-прокси `/s3` (для LAN/туннелей). */
export function resolvePresignedUploadUrl(uploadUrl: string): string {
  if (!import.meta.env.DEV) {
    return uploadUrl;
  }
  try {
    const parsed = new URL(uploadUrl);
    if (parsed.hostname === '127.0.0.1' || parsed.hostname === 'localhost') {
      return `/s3${parsed.pathname}${parsed.search}`;
    }
  } catch {
    // некорректный или уже относительный URL оставляем как есть
  }
  return uploadUrl;
}

const S3_PUT_MAX_ATTEMPTS = 3;
const S3_PUT_RETRY_DELAY_MS = 500;

function isRetryableS3Status(status: number): boolean {
  return status === 408 || status === 429 || status >= 500;
}

function isRetryableS3Error(error: unknown): boolean {
  if (error instanceof TypeError) {
    return true;
  }
  if (error instanceof DOMException && error.name === 'AbortError') {
    return true;
  }
  if (error instanceof Error && 'retryable' in error) {
    return Boolean((error as Error & { retryable?: boolean }).retryable);
  }
  return false;
}

/** Краткое описание сетевой причины обрыва (имя/сообщение) для диагностики. */
function describeS3Error(error: unknown): string {
  if (error instanceof Error) {
    const name = error.name || 'Error';
    return error.message ? `${name}: ${error.message}` : name;
  }
  return String(error);
}

/** Прямой PUT в pre-signed URL (S3), вне JSON API; с ретраями на сетевых обрывах и 5xx. */
export async function putToPresignedUrl(
  uploadUrl: string,
  headers: Record<string, string>,
  body: Blob,
  signal?: AbortSignal,
): Promise<string | null> {
  const url = resolvePresignedUploadUrl(uploadUrl);
  const totalAttempts = S3_PUT_MAX_ATTEMPTS;
  let attempt = 0;
  return retryAsync(
    async () => {
      if (signal?.aborted) {
        throw new UploadAbortedError();
      }
      attempt += 1;
      let put: Response;
      try {
        put = await fetch(url, { method: 'PUT', headers, body, signal });
      } catch (error) {
        // Отмена пользователем — не сетевой обрыв: ретраи не нужны, пробрасываем как отмену.
        if (signal?.aborted) {
          throw new UploadAbortedError();
        }
        // Сетевой обрыв/отмена: причина важна, чтобы отличить обрыв от ответа сервера.
        const details = `attempt ${attempt}/${totalAttempts}, network: ${describeS3Error(error)}`;
        const wrapped = Object.assign(new Error(`S3 PUT aborted (${details})`), {
          retryable: true,
          cause: error,
        });
        throw wrapped;
      }
      if (!put.ok) {
        const details = `attempt ${attempt}/${totalAttempts}`;
        const error = Object.assign(new Error(`S3 PUT failed: ${put.status} (${details})`), {
          retryable: isRetryableS3Status(put.status),
        });
        throw error;
      }
      return put.headers.get('ETag');
    },
    totalAttempts,
    isRetryableS3Error,
    S3_PUT_RETRY_DELAY_MS,
  );
}

/** Пауза между попытками повтора (экспортируется для переиспользования). */
export function delay(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

/** Повторяет асинхронную операцию до `attempts` раз с линейной паузой. */
export async function retryAsync<T>(
  operation: () => Promise<T>,
  attempts: number,
  shouldRetry: (error: unknown) => boolean,
  delayMs = 500,
): Promise<T> {
  let lastError: unknown = null;
  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    try {
      return await operation();
    } catch (error) {
      lastError = error;
      if (isUploadAbortedError(error) || !shouldRetry(error) || attempt >= attempts) {
        throw error;
      }
      await delay(delayMs * attempt);
    }
  }
  throw lastError ?? new Error('Operation failed');
}
