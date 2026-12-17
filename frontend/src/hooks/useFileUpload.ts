import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { UiError } from '../api/http';

import {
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
        throw new UiError('uploadTooLargeFileNotice', () => ({
          name: overFile.name,
          size: `${(overFile.size / (1024 * 1024)).toFixed(1)} ${i18n.t('sizeUnitMiB')}`,
          maxFileSize: limits.max_file_size_mib,
        }));
      }
      const total = totalFilesSize(files);
      const maxTask = maxTaskSizeBytes(limits);
      if (total > maxTask) {
        throw new UiError('uploadTooLargeTotalNotice', () => ({
          total: `${(total / (1024 * 1024 * 1024)).toFixed(2)} ${i18n.t('sizeUnitGiB')}`,
          maxTaskSize: `${limits.max_task_size_gib} ${i18n.t('sizeUnitGiB')}`,
        }));
      }
    }
    setBusy(true);
    let jobId = options?.existingJobId?.trim() || '';
    let uploaded = 0;
    try {
      if (!jobId) {
        jobId = (
          await createJob({
            task_instructions: instructions || undefined,
            expected_files: files.length,
          })
        ).id;
      }
      for (const file of files) {
        // MIME по расширению, если браузер не заполняет file.type (часто для .txt/.csv).
        const contentType = resolveSourceContentType(file);
        const session = await createUploadSession({
          job_id: jobId,
          filename: file.name,
          content_type: contentType,
          size_bytes: file.size,
        });
        await uploadFileForSession(file, session);
        await completeUpload({
          job_id: jobId,
          object_key: session.object_key,
          filename: file.name,
          declared_mime_type: contentType,
          expected_size_bytes: file.size,
        });
        uploaded += 1;
      }
      await confirmJobUploads(jobId);
      await onSuccess(jobId, uploaded);
    } catch (error) {
      // Часть файлов могла уже лечь в задачу — снимаем ожидание «призрачных» слотов.
      if (jobId && uploaded > 0) {
        try {
          await confirmJobUploads(jobId);
        } catch {
          // исходная ошибка аплоада важнее сбоя confirm
        }
      }
      throw error;
    } finally {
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
  };
}
