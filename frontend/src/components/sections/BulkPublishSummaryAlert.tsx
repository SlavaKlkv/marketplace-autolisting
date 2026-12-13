import { Alert, Anchor, Badge, Group, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import { type BulkPublishResponse } from '../../api/client';
import { getPublicationStatusMeta } from '../../utils/statusLabels';

interface BulkPublishSummaryAlertProps {
  summary: BulkPublishResponse;
  onDismiss?: () => void;
}

/** Сводка результатов массовой публикации выбранных карточек на маркетплейс. */
export function BulkPublishSummaryAlert({ summary, onDismiss }: BulkPublishSummaryAlertProps) {
  const { t } = useTranslation();

  return (
    <Alert
      color={summary.failed > 0 ? 'red' : summary.unconfirmed > 0 ? 'yellow' : 'teal'}
      variant="light"
      title={t('marketBulkSummaryTitle')}
      withCloseButton={Boolean(onDismiss)}
      onClose={onDismiss}
    >
      <Stack gap="xs">
        <Text size="xs" fw={500}>
          {t('marketBulkSummaryCounts', {
            total: summary.total,
            published: summary.published,
            unconfirmed: summary.unconfirmed,
            failed: summary.failed,
          })}
        </Text>
        {summary.results.map((item) => {
          const pubMeta = getPublicationStatusMeta(item.status, t);
          return (
            <Group key={item.card_id} justify="space-between" gap="xs" wrap="wrap">
              <Text size="xs" style={{ flex: 1, minWidth: 140 }}>
                {item.title ?? item.card_id}
                {item.error_message ? ` — ${item.error_message}` : ''}
              </Text>
              <Group gap="xs">
                <Badge color={pubMeta.color} variant="light" size="xs">
                  {pubMeta.label}
                </Badge>
                {item.listing_url ? (
                  <Anchor href={item.listing_url} target="_blank" rel="noreferrer" size="xs">
                    {item.listing_id
                      ? `#${item.listing_id} · ${t('marketOpenListing')}`
                      : t('marketOpenListing')}
                  </Anchor>
                ) : null}
                {item.admin_url ? (
                  <Anchor href={item.admin_url} target="_blank" rel="noreferrer" size="xs">
                    {t('marketOpenAdmin')}
                  </Anchor>
                ) : null}
              </Group>
            </Group>
          );
        })}
      </Stack>
    </Alert>
  );
}
