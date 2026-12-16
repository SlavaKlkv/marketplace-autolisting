import { Badge, Group, Stack, Text, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { AdminJobDetail } from '../../../api/client';
import { CopyIdButton } from '../../CopyIdButton';

interface AdminJobDetailHeaderProps {
  detail: AdminJobDetail;
  wfLabel: string;
  wfColor: string;
  embedded: boolean;
  restartButton: React.ReactNode;
}

export function AdminJobDetailHeader({
  detail,
  wfLabel,
  wfColor,
  embedded,
  restartButton,
}: AdminJobDetailHeaderProps) {
  const { t } = useTranslation();

  if (embedded) {
    return (
      <Group justify="space-between" align="center" wrap="wrap" gap="xs">
        <Title order={4} size="h5">
          {t('adminJobDetailHeading')}
        </Title>
        {restartButton}
      </Group>
    );
  }

  return (
    <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
      <Stack gap={4} style={{ minWidth: 0, flex: 1 }}>
        <Group gap="xs" align="center" wrap="wrap">
          <Title order={3} size="h4">
            {t('adminJobDetailHeading')}
          </Title>
          <Badge color={wfColor} variant="light" size="sm">
            {wfLabel}
          </Badge>
        </Group>
        <Group gap={6} align="center" wrap="nowrap">
          <Text size="xs" c="dimmed" ff="monospace" style={{ wordBreak: 'break-all', minWidth: 0 }}>
            {detail.job.id}
          </Text>
          <CopyIdButton value={detail.job.id} />
        </Group>
      </Stack>

      {restartButton}
    </Group>
  );
}
