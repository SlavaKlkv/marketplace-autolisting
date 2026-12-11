import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  completeUpload,
  createJob,
  createUploadSession,
  uploadFileForSession,
} from '../api/client';

export function useFileUpload() {
  const { t } = useTranslation();
  const [files, setFiles] = useState<File[]>([]);
  const [instructions, setInstructions] = useState('');
  const [busy, setBusy] = useState(false);

  const submitUpload = async (onSuccess: (jobId: string, fileCount: number) => Promise<void>) => {
    if (files.length === 0) {
      throw new Error(t('uploadSelectFiles'));
    }
    setBusy(true);
    try {
      const job = await createJob({
        task_instructions: instructions || undefined,
        expected_files: files.length,
      });
      for (const file of files) {
        const session = await createUploadSession({
          job_id: job.id,
          filename: file.name,
          content_type: file.type || 'application/octet-stream',
          size_bytes: file.size,
        });
        await uploadFileForSession(file, session);
        await completeUpload({
          job_id: job.id,
          object_key: session.object_key,
          filename: file.name,
          declared_mime_type: file.type || undefined,
          expected_size_bytes: file.size,
        });
      }
      await onSuccess(job.id, files.length);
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
