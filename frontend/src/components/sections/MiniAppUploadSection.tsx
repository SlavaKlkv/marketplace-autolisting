import {
  Badge,
  Button,
  Card,
  CloseButton,
  FileInput,
  Group,
  Stack,
  Text,
  Textarea,
  Title,
} from '@mantine/core';
import { useState } from 'react';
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

function formatFileSize(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function fileKey(file: File, index: number): string {
  return `${file.name}-${file.size}-${file.lastModified}-${index}`;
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
  // Сбрасываем FileInput после выбора, чтобы имена не дублировались в поле ввода.
  const [pickerKey, setPickerKey] = useState(0);

  const removeFile = (index: number) => {
    onFilesChange(files.filter((_, fileIndex) => fileIndex !== index));
  };

  const clearFiles = () => {
    onFilesChange([]);
  };

  const appendFiles = (value: File | File[] | null) => {
    const incoming = Array.isArray(value) ? value : value ? [value] : [];
    if (incoming.length === 0) {
      return;
    }
    onFilesChange([...files, ...incoming]);
    setPickerKey((current) => current + 1);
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
            {t('limitsSummary', {
              maxFileSize: limits.max_file_size_mib,
              maxTaskSize: limits.max_task_size_gib,
              maxFiles: limits.max_files_per_task,
              maxPdfPages: limits.max_pdf_pages,
            })}
          </Text>
        </div>

        <Stack gap="xs">
          <Group justify="space-between" align="flex-end" gap="sm" wrap="nowrap">
            <Text size="sm" fw={500}>
              {t('uploadFilesLabel')}
            </Text>
            {files.length > 0 ? (
              <Button
                variant="subtle"
                color="gray"
                size="compact-xs"
                onClick={clearFiles}
                disabled={busy}
              >
                {t('uploadFilesClear')}
              </Button>
            ) : null}
          </Group>

          {files.length > 0 ? (
            <Stack gap="xs">
              {files.map((file, index) => (
                <Group
                  key={fileKey(file, index)}
                  justify="space-between"
                  align="flex-start"
                  wrap="nowrap"
                  gap="sm"
                  p="sm"
                  style={{
                    border: '1px solid var(--mantine-color-default-border)',
                    borderRadius: 'var(--mantine-radius-sm)',
                    background: 'var(--mantine-color-body)',
                  }}
                >
                  <Stack gap={2} style={{ minWidth: 0, flex: 1 }}>
                    <Text size="sm" style={{ wordBreak: 'break-word' }}>
                      {file.name}
                    </Text>
                    <Text size="xs" c="dimmed">
                      {formatFileSize(file.size)}
                    </Text>
                  </Stack>
                  <CloseButton
                    aria-label={t('uploadFileRemoveAria', { name: file.name })}
                    onClick={() => removeFile(index)}
                    disabled={busy}
                  />
                </Group>
              ))}
            </Stack>
          ) : null}

          <FileInput
            key={pickerKey}
            placeholder={files.length > 0 ? t('uploadFilesAddMore') : t('uploadFilesPlaceholder')}
            multiple
            onChange={appendFiles}
            disabled={busy}
            aria-label={t('uploadFilesLabel')}
          />
        </Stack>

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
