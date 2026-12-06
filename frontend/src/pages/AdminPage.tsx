import { Card, Stack, Text, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';

export function AdminPage() {
  const { t } = useTranslation();

  return (
    <Card withBorder radius="md" padding="lg">
      <Stack gap="sm">
        <Title order={2}>{t('adminHeading')}</Title>
        <Text size="sm" c="dimmed">
          {t('adminDescription')}
        </Text>
      </Stack>
    </Card>
  );
}
