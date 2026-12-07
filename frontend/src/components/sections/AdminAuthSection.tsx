import { Button, Card, PasswordInput, Stack, Text, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';

interface AdminAuthSectionProps {
  token: string;
  onTokenChange: (value: string) => void;
  busy: boolean;
  onLoadJobs: () => void;
}

export function AdminAuthSection({
  token,
  onTokenChange,
  busy,
  onLoadJobs,
}: AdminAuthSectionProps) {
  const { t } = useTranslation();

  return (
    <Card withBorder radius="md" padding="lg">
      <Stack gap="sm">
        <Title order={2}>{t('adminHeading')}</Title>
        <Text size="sm" c="dimmed">
          {t('adminDescription')}
        </Text>
        <PasswordInput
          label={t('adminTokenLabel')}
          placeholder={t('adminTokenPlaceholder')}
          value={token}
          onChange={(event) => onTokenChange(event.currentTarget.value)}
        />
        <Button loading={busy} onClick={onLoadJobs}>
          {t('adminLoadJobs')}
        </Button>
      </Stack>
    </Card>
  );
}
