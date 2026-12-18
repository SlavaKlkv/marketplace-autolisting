import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  completeUpload,
  createUploadSession,
  uploadFileForSession,
  type UploadSessionPayload,
} from './uploads';

vi.mock('./http', async () => {
  const actual = await vi.importActual<typeof import('./http')>('./http');
  return {
    ...actual,
    request: vi.fn(),
    putToPresignedUrl: vi.fn(),
  };
});

import { putToPresignedUrl, request, resolvePresignedUploadUrl } from './http';

const mockedRequest = vi.mocked(request);
const mockedPut = vi.mocked(putToPresignedUrl);

describe('uploads API', () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it('createUploadSession и completeUpload вызывают нужные эндпоинты', async () => {
    mockedRequest.mockResolvedValueOnce({ upload_session_id: 's1' } as UploadSessionPayload);
    mockedRequest.mockResolvedValueOnce({ source_document_id: 'd1', scan_status: 'PENDING' });

    await createUploadSession({
      job_id: 'job',
      filename: 'a.pdf',
      content_type: 'application/pdf',
      size_bytes: 10,
    });
    await completeUpload({
      job_id: 'job',
      object_key: 'k',
      filename: 'a.pdf',
    });

    expect(mockedRequest).toHaveBeenNthCalledWith(1, '/api/v1/uploads/sessions', {
      method: 'POST',
      body: {
        job_id: 'job',
        filename: 'a.pdf',
        content_type: 'application/pdf',
        size_bytes: 10,
      },
      signal: undefined,
    });
    expect(mockedRequest).toHaveBeenNthCalledWith(2, '/api/v1/uploads/complete', {
      method: 'POST',
      body: { job_id: 'job', object_key: 'k', filename: 'a.pdf' },
      signal: undefined,
    });
  });

  it('uploadFileForSession делает single PUT', async () => {
    mockedPut.mockResolvedValue('"etag"');
    const file = new File(['hello'], 'a.txt', { type: 'text/plain' });
    const session: UploadSessionPayload = {
      upload_session_id: 's1',
      object_key: 'k',
      bucket: 'b',
      upload_url: 'https://s3/put',
      headers: { 'x-amz': '1' },
      multipart: false,
    };

    await uploadFileForSession(file, session);

    expect(mockedPut).toHaveBeenCalledWith('https://s3/put', { 'x-amz': '1' }, file, undefined);
  });

  it('uploadFileForSession требует URL для single upload', async () => {
    const file = new File(['hello'], 'a.txt');
    const session: UploadSessionPayload = {
      upload_session_id: 's1',
      object_key: 'k',
      bucket: 'b',
      upload_url: '',
      headers: {},
      multipart: false,
    };

    await expect(uploadFileForSession(file, session)).rejects.toThrow('Missing upload URL');
  });

  it('uploadFileForSession выполняет multipart с частями', async () => {
    const partSize = 8 * 1024 * 1024;
    const bytes = new Uint8Array(partSize + 100);
    const file = new File([bytes], 'big.bin', { type: 'application/octet-stream' });
    const session: UploadSessionPayload = {
      upload_session_id: 's1',
      object_key: 'k',
      bucket: 'b',
      upload_url: '',
      headers: {},
      multipart: true,
      upload_id: 'up-1',
    };

    mockedRequest
      .mockResolvedValueOnce({ upload_url: 'https://s3/p1', headers: { a: '1' } })
      .mockResolvedValueOnce({ upload_url: 'https://s3/p2', headers: { a: '2' } })
      .mockResolvedValueOnce({ ok: true });
    mockedPut.mockResolvedValueOnce('"etag-1"').mockResolvedValueOnce('"etag-2"');

    await uploadFileForSession(file, session);

    expect(mockedRequest).toHaveBeenCalledWith('/api/v1/uploads/multipart/presign-part', {
      method: 'POST',
      body: { object_key: 'k', upload_id: 'up-1', part_number: 1 },
      signal: undefined,
    });
    expect(mockedRequest).toHaveBeenCalledWith('/api/v1/uploads/multipart/complete', {
      method: 'POST',
      body: {
        object_key: 'k',
        upload_id: 'up-1',
        parts: [
          { part_number: 1, etag: '"etag-1"' },
          { part_number: 2, etag: '"etag-2"' },
        ],
      },
      signal: undefined,
    });
  });

  it('uploadFileForSession повторяет часть multipart после обрыва', async () => {
    const partSize = 8 * 1024 * 1024;
    const bytes = new Uint8Array(partSize + 100);
    const file = new File([bytes], 'big.bin', { type: 'application/octet-stream' });
    const session: UploadSessionPayload = {
      upload_session_id: 's1',
      object_key: 'k',
      bucket: 'b',
      upload_url: '',
      headers: {},
      multipart: true,
      upload_id: 'up-1',
    };

    vi.useFakeTimers();
    try {
      // Первая попытка части 1 падает по сети, повторная — успешна.
      mockedRequest
        .mockResolvedValueOnce({ upload_url: 'https://s3/p1', headers: {} })
        .mockResolvedValueOnce({ upload_url: 'https://s3/p1-retry', headers: {} })
        .mockResolvedValueOnce({ upload_url: 'https://s3/p2', headers: {} })
        .mockResolvedValueOnce({ ok: true });
      mockedPut
        .mockRejectedValueOnce(new TypeError('fetch failed'))
        .mockResolvedValueOnce('"etag-1"')
        .mockResolvedValueOnce('"etag-2"');

      const promise = uploadFileForSession(file, session);
      await vi.advanceTimersByTimeAsync(500);
      await promise;

      expect(mockedPut).toHaveBeenNthCalledWith(
        2,
        'https://s3/p1-retry',
        {},
        expect.any(Blob),
        undefined,
      );
      expect(mockedRequest).toHaveBeenLastCalledWith('/api/v1/uploads/multipart/complete', {
        method: 'POST',
        body: {
          object_key: 'k',
          upload_id: 'up-1',
          parts: [
            { part_number: 1, etag: '"etag-1"' },
            { part_number: 2, etag: '"etag-2"' },
          ],
        },
        signal: undefined,
      });
    } finally {
      vi.useRealTimers();
    }
  });

  it('uploadFileForSession добавляет контекст части к ошибке сетевого обрыва', async () => {
    const partSize = 8 * 1024 * 1024;
    const file = new File([new Uint8Array(partSize * 2)], 'big.bin', {
      type: 'application/octet-stream',
    });
    const session: UploadSessionPayload = {
      upload_session_id: 's1',
      object_key: 'k',
      bucket: 'b',
      upload_url: '',
      headers: {},
      multipart: true,
      upload_id: 'up-1',
    };

    vi.useFakeTimers();
    try {
      mockedRequest.mockResolvedValue({ upload_url: 'https://s3/p1', headers: {} });
      mockedPut.mockRejectedValue(
        new Error('S3 PUT aborted (attempt 3/3, network: TypeError: fetch failed)'),
      );

      const promise = uploadFileForSession(file, session);
      const expectation = expect(promise).rejects.toThrow(
        'S3 PUT aborted (attempt 3/3, network: TypeError: fetch failed) [part 1/2]',
      );
      await vi.advanceTimersByTimeAsync(500 + 1000);
      await expectation;
    } finally {
      vi.useRealTimers();
    }
  });

  it('uploadFileForSession требует upload_id и ETag для multipart', async () => {
    const file = new File(['x'], 'a.bin');
    await expect(
      uploadFileForSession(file, {
        upload_session_id: 's1',
        object_key: 'k',
        bucket: 'b',
        upload_url: '',
        headers: {},
        multipart: true,
      }),
    ).rejects.toThrow('Missing multipart upload_id');

    mockedRequest.mockResolvedValueOnce({ upload_url: 'https://s3/p1', headers: {} });
    mockedPut.mockResolvedValueOnce(null);
    await expect(
      uploadFileForSession(file, {
        upload_session_id: 's1',
        object_key: 'k',
        bucket: 'b',
        upload_url: '',
        headers: {},
        multipart: true,
        upload_id: 'up-1',
      }),
    ).rejects.toThrow('missing ETag');
  });

  it('resolvePresignedUploadUrl перенаправляет локальный MinIO на /s3 в dev и сохраняет внешний URL', () => {
    expect(resolvePresignedUploadUrl('http://127.0.0.1:9000/quarantine/a.pdf?X-Amz=1')).toBe(
      '/s3/quarantine/a.pdf?X-Amz=1',
    );
    expect(resolvePresignedUploadUrl('http://localhost:9000/quarantine/b.pdf?X-Amz=2')).toBe(
      '/s3/quarantine/b.pdf?X-Amz=2',
    );
    expect(resolvePresignedUploadUrl('https://s3.example.com/quarantine/c.pdf?X-Amz=3')).toBe(
      'https://s3.example.com/quarantine/c.pdf?X-Amz=3',
    );
  });
});
