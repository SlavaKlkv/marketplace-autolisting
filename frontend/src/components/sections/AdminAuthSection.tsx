import { Stack, Text, TextInput, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';

interface AdminAuthSectionProps {
  actor?: string;
  onActorChange?: (value: string) => void;
}

export function AdminAuthSection({ actor = '', onActorChange }: AdminAuthSectionProps) {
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

        {onActorChange ? (
          <TextInput
            label={t('adminActorLabel')}
            placeholder={t('adminActorPlaceholder')}
            value={actor}
            onChange={(event) => onActorChange(event.currentTarget.value)}
          />
        ) : null}
      </Stack>
    </div>
  );
}
