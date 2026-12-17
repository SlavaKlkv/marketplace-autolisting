import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  ApiError,
  localizedErrorMessage,
  putToPresignedUrl,
  request,
  UiError,
  UploadAbortedError,
} from './http';
import i18n from '../i18n';

describe('request', () => {
  afterEach(() => {
    void i18n.changeLanguage('ru');
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('отправляет JSON и возвращает тело ответа', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ id: 'job-1' }),
    });
    vi.stubGlobal('fetch', fetchMock);

    const result = await request<{ id: string }>('/api/v1/jobs', {
      method: 'POST',
      body: { task_instructions: 'go' },
      adminToken: 'secret',
      adminActor: 'alice',
    });

    expect(result).toEqual({ id: 'job-1' });
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/jobs', {
      method: 'POST',
      headers: {
        'Accept-Language': 'ru',
        'Content-Type': 'application/json',
        'X-Admin-Token': 'secret',
        'X-Admin-Actor': 'alice',
      },
      body: JSON.stringify({ task_instructions: 'go' }),
    });
  });

  it('бросает ApiError с кодом из JSON-ошибки', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 409,
        json: async () => ({ error: { code: 'STALE_APPROVAL', message: 'устарело' } }),
      }),
    );

    await expect(
      request('/api/v1/cards/1/review', { method: 'POST', body: {} }),
    ).rejects.toMatchObject({
      name: 'ApiError',
      status: 409,
      code: 'STALE_APPROVAL',
      message: 'устарело',
    } satisfies Partial<ApiError>);
  });

  it('использует статус, если тело ошибки не JSON', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 502,
        json: async () => {
          throw new Error('not json');
        },
      }),
    );

    await expect(request('/health')).rejects.toMatchObject({
      status: 502,
      code: null,
      message: 'Сервис временно недоступен. Повторите позже.',
    });
  });

  it.each([
    ['en', 'The card changed. Review and approve the new version.'],
    ['zh-CN', '商品卡已更改，请检查并批准新版本。'],
  ])('локализует ошибку API на %s', async (locale, message) => {
    await i18n.changeLanguage(locale);
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 409,
        json: async () => ({ error: { code: 'STALE_APPROVAL', message: 'устарело' } }),
      }),
    );

    await expect(request('/api/v1/cards/1/review')).rejects.toMatchObject({
      status: 409,
      code: 'STALE_APPROVAL',
      message,
    });
  });

  it('обновляет текст открытого уведомления при смене языка', async () => {
    const notice = new UiError('uploadSelectFiles');
    expect(localizedErrorMessage(notice)).toBe('Добавьте хотя бы один файл каталога');
    await i18n.changeLanguage('en');
    expect(localizedErrorMessage(notice)).toBe('Add at least one catalog file');
    await i18n.changeLanguage('zh-CN');
    expect(localizedErrorMessage(notice)).toBe('请至少添加一个目录文件');
  });

  it('прерывает запрос по timeoutMs', async () => {
    vi.useFakeTimers();
    try {
      const fetchMock = vi.fn(
        (_url: string, init?: RequestInit) =>
          new Promise<Response>((_resolve, reject) => {
            const signal = init?.signal;
            if (!signal) {
              return;
            }
            if (signal.aborted) {
              reject(Object.assign(new Error('Aborted'), { name: 'AbortError' }));
              return;
            }
            signal.addEventListener(
              'abort',
              () => {
                reject(Object.assign(new Error('Aborted'), { name: 'AbortError' }));
              },
              { once: true },
            );
          }),
      );
      vi.stubGlobal('fetch', fetchMock);

      const pending = request('/api/v1/jobs/1/cancel', { method: 'POST', timeoutMs: 50 });
      const expectation = expect(pending).rejects.toMatchObject({ name: 'AbortError' });
      await vi.advanceTimersByTimeAsync(50);
      await expectation;
    } finally {
      vi.useRealTimers();
    }
  });
});

describe('putToPresignedUrl', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('делает PUT и возвращает ETag', async () => {
    const headers = new Headers({ ETag: '"abc"' });
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        headers,
      }),
    );

    const etag = await putToPresignedUrl(
      'https://s3.example/upload',
      { 'Content-Type': 'text/plain' },
      new Blob(['x']),
    );
    expect(etag).toBe('"abc"');
  });

  it('бросает ошибку при неуспешном PUT', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 403,
        headers: new Headers(),
      }),
    );

    await expect(
      putToPresignedUrl('https://s3.example/upload', {}, new Blob(['x'])),
    ).rejects.toThrow(/^S3 PUT failed: 403 \(attempt 1\/3\)$/);
  });

  it('повторяет PUT после сетевого обрыва и возвращает ETag', async () => {
    vi.useFakeTimers();
    try {
      const fetchMock = vi
        .fn()
        .mockRejectedValueOnce(new TypeError('fetch failed'))
        .mockResolvedValueOnce({ ok: true, headers: new Headers({ ETag: '"ok"' }) });
      vi.stubGlobal('fetch', fetchMock);

      const promise = putToPresignedUrl('https://s3.example/upload', {}, new Blob(['x']));
      await vi.advanceTimersByTimeAsync(500);
      await expect(promise).resolves.toBe('"ok"');
      expect(fetchMock).toHaveBeenCalledTimes(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it('повторяет PUT после 5xx, но не после 4xx', async () => {
    vi.useFakeTimers();
    try {
      const fetchMock = vi
        .fn()
        .mockResolvedValueOnce({ ok: false, status: 502, headers: new Headers() })
        .mockResolvedValueOnce({ ok: true, headers: new Headers({ ETag: '"ok"' }) });
      vi.stubGlobal('fetch', fetchMock);

      const promise = putToPresignedUrl('https://s3.example/upload', {}, new Blob(['x']));
      await vi.advanceTimersByTimeAsync(500);
      await expect(promise).resolves.toBe('"ok"');
      expect(fetchMock).toHaveBeenCalledTimes(2);

      const forbidden = vi
        .fn()
        .mockResolvedValue({ ok: false, status: 403, headers: new Headers() });
      vi.stubGlobal('fetch', forbidden);
      await expect(
        putToPresignedUrl('https://s3.example/upload', {}, new Blob(['x'])),
      ).rejects.toThrow(/S3 PUT failed: 403 \(attempt 1\/3\)/);
      expect(forbidden).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it('бросает последнюю сетевую ошибку после исчерпания попыток', async () => {
    vi.useFakeTimers();
    try {
      const fetchMock = vi.fn().mockRejectedValue(new TypeError('fetch failed'));
      vi.stubGlobal('fetch', fetchMock);

      const promise = putToPresignedUrl('https://s3.example/upload', {}, new Blob(['x']));
      const expectation = expect(promise).rejects.toThrow(
        'S3 PUT aborted (attempt 3/3, network: TypeError: fetch failed)',
      );
      await vi.advanceTimersByTimeAsync(500 + 1000);
      await expectation;
      expect(fetchMock).toHaveBeenCalledTimes(3);
    } finally {
      vi.useRealTimers();
    }
  });

  it('отмена по внешнему сигналу прерывает PUT без ретраев', async () => {
    const controller = new AbortController();
    const fetchMock = vi.fn().mockImplementation((_url: string, init: RequestInit) => {
      return new Promise((_resolve, reject) => {
        init.signal?.addEventListener('abort', () =>
          reject(Object.assign(new Error('Aborted'), { name: 'AbortError' })),
        );
      });
    });
    vi.stubGlobal('fetch', fetchMock);

    const promise = putToPresignedUrl(
      'https://s3.example/upload',
      {},
      new Blob(['x']),
      controller.signal,
    );
    controller.abort();

    await expect(promise).rejects.toBeInstanceOf(UploadAbortedError);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('request прокидывает внешний сигнал отмены в fetch', async () => {
    const controller = new AbortController();
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({}) });
    vi.stubGlobal('fetch', fetchMock);

    await request('/api/v1/meta', { signal: controller.signal });

    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/meta',
      expect.objectContaining({ signal: controller.signal }),
    );
  });
});
