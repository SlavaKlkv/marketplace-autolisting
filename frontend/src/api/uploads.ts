import {
  isUploadAbortedError,
  putToPresignedUrl,
  request,
  retryAsync,
  UploadAbortedError,
} from './http';

export interface UploadSessionPayload {
  upload_session_id: string;
  object_key: string;
  bucket: string;
  upload_url: string;
  headers: Record<string, string>;
  multipart: boolean;
  upload_id?: string | null;
}

export const createUploadSession = (
  body: {
    job_id: string;
    filename: string;
    content_type: string;
    size_bytes: number;
  },
  signal?: AbortSignal,
) => request<UploadSessionPayload>('/api/v1/uploads/sessions', { method: 'POST', body, signal });

export const completeUpload = (
  body: {
    job_id: string;
    object_key: string;
    filename: string;
    declared_mime_type?: string;
    expected_size_bytes?: number;
  },
  signal?: AbortSignal,
) =>
  request<{ source_document_id: string; scan_status: string }>('/api/v1/uploads/complete', {
    method: 'POST',
    body,
    signal,
  });

interface PresignPartResponse {
  upload_url: string;
  headers: Record<string, string>;
}

const presignMultipartPart = (
  body: {
    object_key: string;
    upload_id: string;
    part_number: number;
  },
  signal?: AbortSignal,
) =>
  request<PresignPartResponse>('/api/v1/uploads/multipart/presign-part', {
    method: 'POST',
    body,
    signal,
  });

const completeMultipartUpload = (
  body: {
    object_key: string;
    upload_id: string;
    parts: { part_number: number; etag: string }[];
  },
  signal?: AbortSignal,
) =>
  request<{ ok: boolean }>('/api/v1/uploads/multipart/complete', { method: 'POST', body, signal });

const MULTIPART_PART_SIZE = 8 * 1024 * 1024;

const MULTIPART_PART_MAX_ATTEMPTS = 3;

/** Дополняет ошибку части контекстом (`part N/M`) для диагностики. */
function withPartContext(error: unknown, partNumber: number, totalParts: number): Error {
  const base = error instanceof Error ? error : new Error(String(error));
  return Object.assign(base, {
    message: `${base.message} [part ${partNumber}/${totalParts}]`,
  });
}

/** Загружает часть multipart с ретраями: повторный presign + PUT поверх сетевых обрывов. */
async function uploadMultipartPart(
  session: UploadSessionPayload,
  uploadId: string,
  partNumber: number,
  totalParts: number,
  chunk: Blob,
  signal?: AbortSignal,
): Promise<string> {
  return retryAsync(
    async () => {
      if (signal?.aborted) {
        throw new UploadAbortedError();
      }
      // Presign на каждой попытке: если PUT оборвался по сети, URL мог истечь.
      const presigned = await presignMultipartPart(
        {
          object_key: session.object_key,
          upload_id: uploadId,
          part_number: partNumber,
        },
        signal,
      );
      const etag = await putToPresignedUrl(presigned.upload_url, presigned.headers, chunk, signal);
      if (!etag) {
        throw new Error(`S3 multipart PUT part ${partNumber}: missing ETag`);
      }
      return etag;
    },
    MULTIPART_PART_MAX_ATTEMPTS,
    (error) =>
      !isUploadAbortedError(error) &&
      !(error instanceof Error && error.message.includes('missing ETag')),
  ).catch((error: unknown) => {
    // Отмену пользователем не оборачиваем в контекст части — вызывающий ждёт UploadAbortedError.
    if (isUploadAbortedError(error)) {
      throw error;
    }
    throw withPartContext(error, partNumber, totalParts);
  });
}

/** Загружает файл в quarantine по сессии (single PUT или multipart). */
export async function uploadFileForSession(
  file: File,
  session: UploadSessionPayload,
  signal?: AbortSignal,
): Promise<void> {
  if (signal?.aborted) {
    throw new UploadAbortedError();
  }
  if (!session.multipart) {
    if (!session.upload_url) {
      throw new Error('Missing upload URL');
    }
    await putToPresignedUrl(session.upload_url, session.headers, file, signal);
    return;
  }
  const uploadId = session.upload_id;
  if (!uploadId) {
    throw new Error('Missing multipart upload_id');
  }
  const totalParts = Math.ceil(file.size / MULTIPART_PART_SIZE);
  const parts: { part_number: number; etag: string }[] = [];
  let partNumber = 1;
  for (let offset = 0; offset < file.size; offset += MULTIPART_PART_SIZE) {
    if (signal?.aborted) {
      throw new UploadAbortedError();
    }
    const chunk = file.slice(offset, Math.min(offset + MULTIPART_PART_SIZE, file.size));
    const etag = await uploadMultipartPart(
      session,
      uploadId,
      partNumber,
      totalParts,
      chunk,
      signal,
    );
    parts.push({ part_number: partNumber, etag });
    partNumber += 1;
  }
  await completeMultipartUpload(
    {
      object_key: session.object_key,
      upload_id: uploadId,
      parts,
    },
    signal,
  );
}
