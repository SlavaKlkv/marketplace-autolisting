import { useCallback, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { isTelegramEnvironment } from '../adapters/telegram';
import { UploadAbortedError, UiError, isUploadAbortedError } from '../api/http';

import {
  cancelJob,
  completeUpload,
  confirmJobUploads,
  createJob,
  createUploadSession,
  uploadFileForSession,
  type SystemLimits,
} from '../api/client';
import { resolveSourceContentType } from '../utils/sourceFormats';
import { maxFileSizeBytes, maxTaskSizeBytes, totalFilesSize } from '../utils/uploadLimits';

export function useFileUpload(limits?: SystemLimits) {
  const { i18n } = useTranslation();
  const [files, setFiles] = useState<File[]>([]);
  const [instructions, setInstructions] = useState('');
  const [busy, setBusy] = useState(false);
  // Активный запрос загрузки: прерываем его по кнопке «Отменить».
  const abortRef = useRef<AbortController | null>(null);

  const cancelUpload = useCallback(() => {
    abortRef.current?.abort();
  }, []);

  const submitUpload = async (
    onSuccess: (jobId: string, fileCount: number) => Promise<void>,
    options?: { existingJobId?: string },
  ) => {
    if (files.length === 0) {
      throw new UiError('uploadSelectFiles');
    }
    if (limits) {
      const maxFile = maxFileSizeBytes(limits);
      const overFile = files.find((file) => file.size > maxFile);
      if (overFile) {
        throw new UiError(
          isTelegramEnvironment() ? 'uploadTooLargeFileNoticeBot' : 'uploadTooLargeFileNotice',
          () => ({
            name: overFile.name,
            size: `${(overFile.size / (1024 * 1024)).toFixed(1)} ${i18n.t('sizeUnitMiB')}`,
            maxFileSize: limits.max_file_size_mib,
          }),
        );
      }
      const total = totalFilesSize(files);
      const maxTask = maxTaskSizeBytes(limits);
      if (total > maxTask) {
        throw new UiError(
          isTelegramEnvironment() ? 'uploadTooLargeTotalNoticeBot' : 'uploadTooLargeTotalNotice',
          () => ({
            total: `${(total / (1024 * 1024 * 1024)).toFixed(2)} ${i18n.t('sizeUnitGiB')}`,
            maxTaskSize: `${limits.max_task_size_gib} ${i18n.t('sizeUnitGiB')}`,
          }),
        );
      }
    }
    const controller = new AbortController();
    abortRef.current = controller;
    setBusy(true);
    let jobId = options?.existingJobId?.trim() || '';
    let uploaded = 0;
    const isAborted = () => controller.signal.aborted;
    try {
      if (!jobId) {
        const created = await createJob({
          task_instructions: instructions || undefined,
          expected_files: files.length,
        });
        jobId = created.id;
      }
      if (isAborted()) {
        throw new UploadAbortedError();
      }
      for (const file of files) {
        if (isAborted()) {
          throw new UploadAbortedError();
        }
        // MIME по расширению, если браузер не заполняет file.type (часто для .txt/.csv).
        const contentType = resolveSourceContentType(file);
        const session = await createUploadSession(
          {
            job_id: jobId,
            filename: file.name,
            content_type: contentType,
            size_bytes: file.size,
          },
          controller.signal,
        );
        await uploadFileForSession(file, session, controller.signal);
        if (isAborted()) {
          throw new UploadAbortedError();
        }
        await completeUpload(
          {
            job_id: jobId,
            object_key: session.object_key,
            filename: file.name,
            declared_mime_type: contentType,
            expected_size_bytes: file.size,
          },
          controller.signal,
        );
        uploaded += 1;
      }
      await confirmJobUploads(jobId);
      await onSuccess(jobId, uploaded);
    } catch (rawError) {
      // Пользователь отменил загрузку: прерываем текущий запрос и отменяем саму задачу,
      // чтобы частично загруженные файлы не ушли в обработку и задача не висела вечно.
      const aborted = isAborted() || isUploadAbortedError(rawError);
      const error = aborted ? new UploadAbortedError() : rawError;
      if (aborted && jobId) {
        try {
          await cancelJob(jobId);
        } catch {
          // Причина отмены важнее сбоя /cancel; задачу добьёт reconcile по дедлайну.
        }
      } else if (jobId && uploaded > 0) {
        // Часть файлов могла уже лечь в задачу — снимаем ожидание «призрачных» слотов.
        try {
          await confirmJobUploads(jobId);
        } catch {
          // исходная ошибка аплоада важнее сбоя confirm
        }
      }
      throw error;
    } finally {
      abortRef.current = null;
      setBusy(false);
    }
  };

  return {
    files,
    setFiles,
    instructions,
    setInstructions,
    busy,
    setBusy,
    submitUpload,
    cancelUpload,
  };
}
