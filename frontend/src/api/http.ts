/** Общий HTTP-транспорт для JSON API (`/api/v1/...`). */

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

export interface JsonRequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT';
  body?: unknown;
  adminToken?: string;
  adminActor?: string;
}

export async function request<T>(path: string, options: JsonRequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {};
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (options.adminToken) {
    headers['X-Admin-Token'] = options.adminToken;
  }
  if (options.adminActor) {
    headers['X-Admin-Actor'] = options.adminActor;
  }
  const response = await fetch(path, {
    method: options.method ?? 'GET',
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });
  if (!response.ok) {
    let code: string | null = null;
    let message = `Ошибка запроса: ${response.status}`;
    try {
      const data = (await response.json()) as { error?: { code?: string; message?: string } };
      code = data.error?.code ?? null;
      message = data.error?.message ?? message;
    } catch {
      // тело ответа не JSON — остаётся сообщение по умолчанию
    }
    throw new ApiError(response.status, code, message);
  }
  return (await response.json()) as T;
}

/** Прямой PUT в pre-signed URL (S3), вне JSON API. */
export async function putToPresignedUrl(
  uploadUrl: string,
  headers: Record<string, string>,
  body: Blob,
): Promise<string | null> {
  const put = await fetch(uploadUrl, {
    method: 'PUT',
    headers,
    body,
  });
  if (!put.ok) {
    throw new Error(`S3 PUT failed: ${put.status}`);
  }
  return put.headers.get('ETag');
}
