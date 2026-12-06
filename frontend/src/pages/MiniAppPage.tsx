import { Badge, Card, Group, Stack, Text, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { MetaPayload } from '../api/client';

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
      </Stack>
    </Card>
  );
}
