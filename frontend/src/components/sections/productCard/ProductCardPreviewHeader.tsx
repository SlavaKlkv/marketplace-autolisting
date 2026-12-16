import { Badge, Group, Loader, SegmentedControl, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { CardLocaleCode } from '../../../api/client';
import { fieldOriginMeta } from './fieldOriginLabel';

interface ProductCardPreviewHeaderProps {
  approvalLabel: string;
  approvalColor: string;
  marketplace: string;
  categoryDraft: string;
  categoryOrigin: string | undefined;
  locale: CardLocaleCode;
  busy: boolean;
  isLocaleTranslating: boolean;
  isLocaleMissing: boolean;
  onLocaleSwitch: (locale: CardLocaleCode) => void;
}

export function ProductCardPreviewHeader({
  approvalLabel,
  approvalColor,
  marketplace,
  categoryDraft,
  categoryOrigin,
  locale,
  busy,
  isLocaleTranslating,
  isLocaleMissing,
  onLocaleSwitch,
}: ProductCardPreviewHeaderProps) {
  const { t } = useTranslation();

  return (
    <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
      <Stack gap={6} style={{ minWidth: 0, flex: '1 1 240px' }}>
        <Group gap="xs" align="center" wrap="wrap">
          <Text size="xs" fw={600} c="dimmed" tt="uppercase">
            {t('sideBySideHeading')}
          </Text>
          <Badge color={approvalColor} variant="light" size="sm">
            {approvalLabel}
          </Badge>
          {marketplace ? (
            <Badge color="gray" variant="light" size="sm">
              {t('marketplaceTargetLabel')}: {marketplace}
            </Badge>
          ) : null}
        </Group>
        <Group gap={6} wrap="wrap">
          <Text size="xs" c="dimmed">
            {categoryDraft.trim() || t('categoryNotSet')}
          </Text>
          {(() => {
            const meta = categoryDraft.trim() ? fieldOriginMeta(categoryOrigin, t) : null;
            return meta ? (
              <Badge color={meta.color} variant="light" size="xs">
                {meta.label}
              </Badge>
            ) : null;
          })()}
        </Group>
      </Stack>

      <Stack gap={4} align="flex-end">
        <SegmentedControl
          aria-label={t('cardLocaleLabel')}
          size="xs"
          value={locale}
          disabled={busy}
          onChange={(value) => onLocaleSwitch(value as CardLocaleCode)}
          data={[
            { label: 'RU', value: 'ru' },
            { label: 'EN', value: 'en' },
            { label: '中文', value: 'zh-CN' },
          ]}
        />
        {isLocaleTranslating && isLocaleMissing ? (
          <Group gap={6} align="center" wrap="nowrap" role="status" aria-live="polite">
            <Loader size={12} aria-hidden="true" />
            <Text size="xs" c="dimmed">
              {t('cardLocaleTranslating')}
            </Text>
          </Group>
        ) : null}
      </Stack>
    </Group>
  );
}
