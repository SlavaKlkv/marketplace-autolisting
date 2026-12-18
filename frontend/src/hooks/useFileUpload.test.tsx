import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import '../i18n';
import { useFileUpload } from './useFileUpload';

const createJob = vi.fn();
const createUploadSession = vi.fn();
const uploadFileForSession = vi.fn();
const completeUpload = vi.fn();
const confirmJobUploads = vi.fn();
const cancelJob = vi.fn();

vi.mock('../api/client', () => ({
  createJob: (...args: unknown[]) => createJob(...args),
  createUploadSession: (...args: unknown[]) => createUploadSession(...args),
  uploadFileForSession: (...args: unknown[]) => uploadFileForSession(...args),
  completeUpload: (...args: unknown[]) => completeUpload(...args),
  confirmJobUploads: (...args: unknown[]) => confirmJobUploads(...args),
  cancelJob: (...args: unknown[]) => cancelJob(...args),
}));

describe('useFileUpload', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('не начинает загрузку, если файл больше лимита на файл', async () => {
    const limits = {
      max_file_size_mib: 1,
      max_task_size_gib: 1,
      max_files_per_task: 5,
      max_pdf_pages: 100,
      multipart_threshold_mib: 20,
    };
    const big = new File(['x'.repeat(2 * 1024 * 1024)], 'too-big.pdf', { type: 'application/pdf' });
    const { result } = renderHook(() => useFileUpload(limits));
    act(() => {
      result.current.setFiles([big]);
    });

    await act(async () => {
      await expect(result.current.submitUpload(async () => undefined)).rejects.toThrow(
        /больше лимита 1 МБ/,
      );
    });
    expect(createJob).not.toHaveBeenCalled();
  });

  it('не начинает загрузку, если сумма размеров больше лимита задачи', async () => {
    const limits = {
      max_file_size_mib: 1024,
      max_task_size_gib: 1,
      max_files_per_task: 5,
      max_pdf_pages: 100,
      multipart_threshold_mib: 20,
    };
    const first = new File(['a'], 'a.pdf', { type: 'application/pdf' });
    Object.defineProperty(first, 'size', { value: 700 * 1024 * 1024 });
    const second = new File(['b'], 'b.pdf', { type: 'application/pdf' });
    Object.defineProperty(second, 'size', { value: 700 * 1024 * 1024 });
    const { result } = renderHook(() => useFileUpload(limits));
    act(() => {
      result.current.setFiles([first, second]);
    });

    await act(async () => {
      await expect(result.current.submitUpload(async () => undefined)).rejects.toThrow(
        /больше лимита загрузки 1 ГБ/,
      );
    });
    expect(createJob).not.toHaveBeenCalled();
  });

  it('в клиенте Telegram сообщение о лимите по-прежнему про лимит бота и Mini App', async () => {
    const limits = {
      max_file_size_mib: 1,
      max_task_size_gib: 1,
      max_files_per_task: 5,
      max_pdf_pages: 100,
      multipart_threshold_mib: 20,
    };
    const big = new File(['x'.repeat(2 * 1024 * 1024)], 'too-big.pdf', { type: 'application/pdf' });
    (window as unknown as { Telegram?: unknown }).Telegram = {
      WebApp: { initData: 'query_id=1', platform: 'weba' },
    };
    try {
      const { result } = renderHook(() => useFileUpload(limits));
      act(() => {
        result.current.setFiles([big]);
      });

      await act(async () => {
        await expect(result.current.submitUpload(async () => undefined)).rejects.toThrow(
          /больше лимита бота 1 МБ/,
        );
      });
    } finally {
      Reflect.deleteProperty(window, 'Telegram');
      document.documentElement.removeAttribute('data-tg-webapp');
    }
  });

  it('отклоняет отправку без файлов', async () => {
    const { result } = renderHook(() => useFileUpload());
    await expect(result.current.submitUpload(async () => undefined)).rejects.toThrow(
      'Добавьте хотя бы один файл',
    );
  });

  it('создаёт job, загружает файлы и вызывает onSuccess', async () => {
    createJob.mockResolvedValue({ id: 'job-42' });
    createUploadSession.mockResolvedValue({
      object_key: 'obj/1',
      upload_url: 'https://s3',
      headers: {},
      multipart: false,
    });
    uploadFileForSession.mockResolvedValue(undefined);
    completeUpload.mockResolvedValue({ source_document_id: 'd1', scan_status: 'PENDING' });
    confirmJobUploads.mockResolvedValue({ id: 'job-42' });

    const onSuccess = vi.fn().mockResolvedValue(undefined);
    const file = new File(['data'], 'catalog.pdf', { type: 'application/pdf' });
    const { result } = renderHook(() => useFileUpload());

    act(() => {
      result.current.setFiles([file]);
      result.current.setInstructions('аккуратно');
    });

    await act(async () => {
      await result.current.submitUpload(onSuccess);
    });

    expect(createJob).toHaveBeenCalledWith({ task_instructions: 'аккуратно', expected_files: 1 });
    expect(createUploadSession).toHaveBeenCalledWith(
      {
        job_id: 'job-42',
        filename: 'catalog.pdf',
        content_type: 'application/pdf',
        size_bytes: file.size,
      },
      expect.any(AbortSignal),
    );
    expect(uploadFileForSession).toHaveBeenCalledWith(
      file,
      expect.objectContaining({ object_key: 'obj/1' }),
      expect.any(AbortSignal),
    );
    expect(completeUpload).toHaveBeenCalledWith(
      {
        job_id: 'job-42',
        object_key: 'obj/1',
        filename: 'catalog.pdf',
        declared_mime_type: 'application/pdf',
        expected_size_bytes: file.size,
      },
      expect.any(AbortSignal),
    );
    expect(confirmJobUploads).toHaveBeenCalledWith('job-42');
    expect(onSuccess).toHaveBeenCalledWith('job-42', 1);
    await waitFor(() => expect(result.current.busy).toBe(false));
  });

  it('после частичного аплоада всё равно confirm-uploads, чтобы не ждать призрачные файлы', async () => {
    createJob.mockResolvedValue({ id: 'job-partial' });
    createUploadSession.mockResolvedValue({
      object_key: 'obj/1',
      upload_url: 'https://s3',
      headers: {},
      multipart: false,
    });
    uploadFileForSession.mockResolvedValue(undefined);
    completeUpload
      .mockResolvedValueOnce({ source_document_id: 'd1', scan_status: 'PENDING' })
      .mockRejectedValueOnce(new Error('network'));
    confirmJobUploads.mockResolvedValue({ id: 'job-partial' });

    const fileA = new File(['a'], 'a.pdf', { type: 'application/pdf' });
    const fileB = new File(['b'], 'b.pdf', { type: 'application/pdf' });
    const { result } = renderHook(() => useFileUpload());
    act(() => {
      result.current.setFiles([fileA, fileB]);
    });

    await act(async () => {
      await expect(result.current.submitUpload(async () => undefined)).rejects.toThrow('network');
    });
    expect(confirmJobUploads).toHaveBeenCalledWith('job-partial');
  });

  it('отмена прерывает загрузку, отменяет задачу и не вызывает onSuccess', async () => {
    createJob.mockResolvedValue({ id: 'job-cancel' });
    createUploadSession.mockResolvedValue({
      object_key: 'obj/1',
      upload_url: 'https://s3',
      headers: {},
      multipart: false,
    });
    // Загрузка «висит», пока пользователь не нажмёт отмену.
    uploadFileForSession.mockImplementation(
      (_file: File, _session: unknown, signal?: AbortSignal) =>
        new Promise((_resolve, reject) => {
          signal?.addEventListener('abort', () => reject(new Error('aborted')));
        }),
    );
    cancelJob.mockResolvedValue({ id: 'job-cancel', workflow_status: 'CANCELLED' });

    const onSuccess = vi.fn().mockResolvedValue(undefined);
    const file = new File(['data'], 'catalog.pdf', { type: 'application/pdf' });
    const { result } = renderHook(() => useFileUpload());
    act(() => {
      result.current.setFiles([file]);
    });

    const pending = result.current.submitUpload(onSuccess);
    await waitFor(() => expect(uploadFileForSession).toHaveBeenCalled());
    act(() => result.current.cancelUpload());

    await act(async () => {
      await expect(pending).rejects.toMatchObject({ name: 'UploadAbortedError' });
    });
    expect(cancelJob).toHaveBeenCalledWith('job-cancel');
    expect(confirmJobUploads).not.toHaveBeenCalled();
    expect(onSuccess).not.toHaveBeenCalled();
    await waitFor(() => expect(result.current.busy).toBe(false));
  });
});
