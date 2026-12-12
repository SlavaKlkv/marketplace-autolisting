import { Button, Flex, PasswordInput, Stack, Text, TextInput, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { MetaPayload } from '../../api/meta';

interface AdminAuthSectionProps {
  token: string;
  onTokenChange: (value: string) => void;
  actor?: string;
  onActorChange?: (value: string) => void;
  busy: boolean;
  onLoadJobs: () => void;
  environment?: MetaPayload['environment'];
}

export function AdminAuthSection({
  token,
  onTokenChange,
  actor = '',
  onActorChange,
  busy,
  onLoadJobs,
  environment,
}: AdminAuthSectionProps) {
  const { t } = useTranslation();
  const tokenPlaceholder =
    environment === 'dev' ? t('adminTokenPlaceholderDev') : t('adminTokenPlaceholder');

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

        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (!busy) {
              onLoadJobs();
            }
          }}
        >
          <Flex
            direction={{ base: 'column', sm: 'row' }}
            align={{ base: 'stretch', sm: 'flex-end' }}
            gap="sm"
          >
            <PasswordInput
              style={{ flex: 1, minWidth: 0 }}
              label={t('adminTokenLabel')}
              placeholder={tokenPlaceholder}
              value={token}
              onChange={(event) => onTokenChange(event.currentTarget.value)}
            />
            {onActorChange ? (
              <TextInput
                style={{ flex: 1, minWidth: 0 }}
                label={t('adminActorLabel')}
                placeholder={t('adminActorPlaceholder')}
                value={actor}
                onChange={(event) => onActorChange(event.currentTarget.value)}
              />
            ) : null}
            <Button type="submit" loading={busy}>
              {t('adminLoadJobs')}
            </Button>
          </Flex>
        </form>
      </Stack>
    </div>
  );
}
