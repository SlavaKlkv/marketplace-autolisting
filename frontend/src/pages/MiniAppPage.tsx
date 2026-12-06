import { useState } from 'react';
import { Badge, Button, Card, FileInput, Group, Stack, Text, Textarea, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import {
  completeUpload,
  createJob,
  createUploadSession,
  type MetaPayload,
} from '../api/client';

interface MiniAppPageProps {
  meta?: MetaPayload;
}

const DEFAULT_FORMATS = [
  'PDF',
  'DOCX',
  'PPTX',
  'JPEG',
  'PNG',
  'TIFF',
  'WEBP',
  'TXT',
  'CSV',
  'XLSX',
];

export function MiniAppPage({ meta }: MiniAppPageProps) {
  const { t } = useTranslation();
  const formats = meta?.supported_formats ?? DEFAULT_FORMATS;
  const limits = meta?.limits ?? {
    max_file_size_mib: 256,
    max_task_size_gib: 1,
    max_files_per_task: 20,
    max_pdf_pages: 500,
    multipart_threshold_mib: 100,
  };
  const [files, setFiles] = useState<File[]>([]);
  const [instructions, setInstructions] = useState('');
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const onSubmit = async () => {
    if (files.length === 0) {
      setStatus(t('uploadSelectFiles'));
      return;
    }
    setBusy(true);
    setStatus(null);
    try {
      const job = await createJob({ task_instructions: instructions || undefined });
      for (const file of files) {
        const session = await createUploadSession({
          job_id: job.id,
          filename: file.name,
          content_type: file.type || 'application/octet-stream',
          size_bytes: file.size,
        });
        if (!session.multipart && session.upload_url) {
          const put = await fetch(session.upload_url, {
            method: 'PUT',
            headers: session.headers,
            body: file,
          });
          if (!put.ok) {
            throw new Error(`S3 PUT failed: ${put.status}`);
          }
        }
        await completeUpload({
          job_id: job.id,
          object_key: session.object_key,
          filename: file.name,
          declared_mime_type: file.type || undefined,
          expected_size_bytes: file.size,
        });
      }
      setStatus(t('uploadSuccess', { jobId: job.id, count: files.length }));
    } catch (error) {
      setStatus(error instanceof Error ? error.message : t('uploadFailed'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card withBorder radius="md" padding="lg">
      <Stack gap="md">
        <Title order={2}>{t('miniAppHeading')}</Title>
        <Text size="sm" c="dimmed">
          {t('miniAppDescription')}
        </Text>

        <div>
          <Text size="xs" fw={600} mb="xs">
            {t('supportedFormatsLabel')}
          </Text>
          <Group gap="xs">
            {formats.map((format) => (
              <Badge key={format} variant="light" color="gray">
                {format}
              </Badge>
            ))}
          </Group>
        </div>

        <div>
          <Text size="xs" fw={600} mb="xs">
            {t('limitsLabel')}
          </Text>
          <Text size="sm" c="dimmed">
            {`≤ ${limits.max_file_size_mib} MiB / файл · ≤ ${limits.max_task_size_gib} GiB / задача · ≤ ${limits.max_files_per_task} файлов · ≤ ${limits.max_pdf_pages} стр. PDF`}
          </Text>
        </div>

        <FileInput
          label={t('uploadFilesLabel')}
          placeholder={t('uploadFilesPlaceholder')}
          multiple
          value={files}
          onChange={(value) => setFiles(Array.isArray(value) ? value : value ? [value] : [])}
        />
        <Textarea
          label={t('taskInstructionsLabel')}
          placeholder={t('taskInstructionsPlaceholder')}
          minRows={3}
          value={instructions}
          onChange={(event) => setInstructions(event.currentTarget.value)}
        />
        <Button onClick={() => void onSubmit()} loading={busy}>
          {t('uploadSubmit')}
        </Button>
        {status ? (
          <Text size="sm" c="dimmed">
            {status}
          </Text>
        ) : null}
      </Stack>
    </Card>
  );
}
