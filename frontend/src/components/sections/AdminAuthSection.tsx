import { Button, Flex, PasswordInput, Stack, Text, Title } from '@mantine/core';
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
    <div className="mp-surface" style={{ padding: '24px' }}>
      <Stack gap="md">
        <div>
          <Title order={2} size="h3">
            {t('adminHeading')}
          </Title>
          <Text size="sm" c="dimmed" mt={4}>
            {t('adminDescription')}
          </Text>
        </div>

        <Flex
          direction={{ base: 'column', sm: 'row' }}
          align={{ base: 'stretch', sm: 'flex-end' }}
          gap="sm"
        >
          <PasswordInput
            style={{ flex: 1, minWidth: 0 }}
            label={t('adminTokenLabel')}
            placeholder={t('adminTokenPlaceholder')}
            value={token}
            onChange={(event) => onTokenChange(event.currentTarget.value)}
          />
          <Button loading={busy} onClick={onLoadJobs}>
            {t('adminLoadJobs')}
          </Button>
        </Flex>
      </Stack>
    </div>
  );
}
