import { Badge, Button, Card, FileInput, Group, Stack, Text, Textarea, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { SystemLimits } from '../../api/client';

interface MiniAppUploadSectionProps {
  formats: string[];
  limits: SystemLimits;
  files: File[];
  onFilesChange: (files: File[]) => void;
  instructions: string;
  onInstructionsChange: (value: string) => void;
  busy: boolean;
  onSubmit: () => void;
}

export function MiniAppUploadSection({
  formats,
  limits,
  files,
  onFilesChange,
  instructions,
  onInstructionsChange,
  busy,
  onSubmit,
}: MiniAppUploadSectionProps) {
  const { t } = useTranslation();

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
            {t('limitsSummary', {
              maxFileSize: limits.max_file_size_mib,
              maxTaskSize: limits.max_task_size_gib,
              maxFiles: limits.max_files_per_task,
              maxPdfPages: limits.max_pdf_pages,
            })}
          </Text>
        </div>

        <FileInput
          label={t('uploadFilesLabel')}
          placeholder={t('uploadFilesPlaceholder')}
          multiple
          value={files}
          onChange={(value) => onFilesChange(Array.isArray(value) ? value : value ? [value] : [])}
        />
        <Textarea
          label={t('taskInstructionsLabel')}
          placeholder={t('taskInstructionsPlaceholder')}
          minRows={3}
          value={instructions}
          onChange={(event) => onInstructionsChange(event.currentTarget.value)}
        />
        <Button onClick={onSubmit} loading={busy}>
          {t('uploadSubmit')}
        </Button>
      </Stack>
    </Card>
  );
}
