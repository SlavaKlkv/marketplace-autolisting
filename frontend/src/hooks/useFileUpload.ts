import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  completeUpload,
  confirmJobUploads,
  createJob,
  createUploadSession,
  uploadFileForSession,
} from '../api/client';
import { resolveSourceContentType } from '../utils/sourceFormats';

export function useFileUpload() {
  const { t } = useTranslation();
  const [files, setFiles] = useState<File[]>([]);
  const [instructions, setInstructions] = useState('');
  const [busy, setBusy] = useState(false);

  const submitUpload = async (
    onSuccess: (jobId: string, fileCount: number) => Promise<void>,
    options?: { existingJobId?: string },
  ) => {
    if (files.length === 0) {
      throw new Error(t('uploadSelectFiles'));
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
