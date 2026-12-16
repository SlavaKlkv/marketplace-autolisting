import { Anchor, Badge, Button, Group, Stack, Text, Tooltip } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import {
  type CardPublicationSummary,
  type MarketplaceReadinessReport,
  type MarketplaceStatus,
} from '../../api/client';
import { getPublicationStatusMeta } from '../../utils/statusLabels';
import {
  MarketplaceReadinessBanner,
  MarketplaceReadinessIssueList,
} from './MarketplaceReadinessBanner';

interface CardMarketplacePanelProps {
  isApproved: boolean;
  busy: boolean;
  marketplaceStatus: MarketplaceStatus | null;
  marketplacePublication: CardPublicationSummary | null;
  marketplaceReadiness: MarketplaceReadinessReport | null;
  /** Баннер готовности уже показан — повторно не показываем. */
  marketplaceReadinessAcknowledged?: boolean;
  onMarketplaceReadinessDismiss?: () => void;
  onCheckMarketplaceReadiness?: () => void;
  onPublishToMarketplace?: () => void;
  onRefreshMarketplacePublication?: () => void;
  checkingMarketplaceReadiness?: boolean;
  publishingToMarketplace?: boolean;
  refreshingMarketplacePublication?: boolean;
}

export function CardMarketplacePanel({
  isApproved,
  busy,
  marketplaceStatus,
  marketplacePublication,
  marketplaceReadiness,
  marketplaceReadinessAcknowledged = false,
  onMarketplaceReadinessDismiss,
  onCheckMarketplaceReadiness,
  onPublishToMarketplace,
  onRefreshMarketplacePublication,
  checkingMarketplaceReadiness = false,
  publishingToMarketplace = false,
  refreshingMarketplacePublication = false,
}: CardMarketplacePanelProps) {
  const { t } = useTranslation();

  const marketPubMeta = marketplacePublication
    ? getPublicationStatusMeta(marketplacePublication.status, t)
    : null;
  const marketDisconnected = marketplaceStatus?.connected === false;
  const publishOrRefreshBusy = publishingToMarketplace || refreshingMarketplacePublication;
  const marketBusy =
    checkingMarketplaceReadiness || publishingToMarketplace || refreshingMarketplacePublication;

  return (
    <Stack gap="xs" className="mp-surface-subtle" p="sm">
      <Group justify="space-between" align="center" wrap="wrap" gap="xs">
        <Text fw={600} size="sm">
          {t('marketTitle')}
        </Text>
        <Group gap="xs">
          {marketplaceStatus ? (
            <Badge color={marketplaceStatus.connected ? 'teal' : 'gray'} variant="light" size="xs">
              {marketplaceStatus.connected ? t('marketConnected') : t('marketDisconnected')}
            </Badge>
          ) : null}
          {marketPubMeta ? (
            <Badge color={marketPubMeta.color} variant="light" size="sm">
              {marketPubMeta.label}
            </Badge>
          ) : null}
        </Group>
      </Group>

      {marketplaceStatus && !marketplaceStatus.connected ? (
        <Text size="xs" c="dimmed">
          {t('marketDisconnectedHint')}
        </Text>
      ) : null}

      {!isApproved ? (
        <Text size="xs" c="dimmed">
          {t('marketPublishRequiresApproval')}
        </Text>
      ) : null}

      <Group gap="xs" wrap="wrap">
        {onCheckMarketplaceReadiness ? (
          <Button
            size="xs"
            variant="default"
            disabled={busy || publishOrRefreshBusy}
            loading={checkingMarketplaceReadiness}
            onClick={onCheckMarketplaceReadiness}
          >
            {t('marketCheckReadiness')}
          </Button>
        ) : null}
        {onPublishToMarketplace ? (
          <Tooltip label={t('marketDisconnectedHint')} disabled={!marketDisconnected}>
            <span title={marketDisconnected ? t('marketDisconnectedHint') : undefined}>
              <Button
                size="xs"
                color="blue"
                disabled={!isApproved || busy || marketBusy || marketDisconnected}
                loading={publishingToMarketplace}
                title={
                  marketDisconnected
                    ? t('marketDisconnectedHint')
                    : !isApproved
                      ? t('marketPublishRequiresApproval')
                      : undefined
                }
                onClick={onPublishToMarketplace}
              >
                {t('marketPublishCard')}
              </Button>
            </span>
          </Tooltip>
        ) : null}
        {onRefreshMarketplacePublication && marketplacePublication ? (
          <Button
            size="xs"
            variant="subtle"
            disabled={busy || marketBusy}
            loading={refreshingMarketplacePublication}
            onClick={onRefreshMarketplacePublication}
          >
            {t('marketRefreshStatus')}
          </Button>
        ) : null}
      </Group>

      {marketplaceReadiness && !marketplaceReadinessAcknowledged ? (
        <MarketplaceReadinessBanner
          report={marketplaceReadiness}
          onDismiss={onMarketplaceReadinessDismiss}
        />
      ) : null}

      {marketplacePublication ? (
        <Stack gap={4}>
          {marketplacePublication.listing_id ? (
            <Group gap="xs" wrap="wrap">
              <Text size="xs" fw={500}>
                {t('marketListingIdLabel')}: {marketplacePublication.listing_id}
              </Text>
              {marketplacePublication.listing_url ? (
                <Anchor
                  href={marketplacePublication.listing_url}
                  target="_blank"
                  rel="noreferrer"
                  size="xs"
                >
                  {t('marketOpenListing')}
                </Anchor>
              ) : null}
              {marketplacePublication.admin_url ? (
                <Anchor
                  href={marketplacePublication.admin_url}
                  target="_blank"
                  rel="noreferrer"
                  size="xs"
                >
                  {t('marketOpenAdmin')}
                </Anchor>
              ) : null}
            </Group>
          ) : null}
          {marketplacePublication.confirmed_via_readback ? (
            <Text size="xs" c="teal">
              ✓ {t('marketConfirmedReadback')}
            </Text>
          ) : null}
          {marketplacePublication.error_message ? (
            <Text size="xs" c="red">
              {marketplacePublication.error_message}
            </Text>
          ) : null}
          <MarketplaceReadinessIssueList issues={marketplacePublication.issues} />
        </Stack>
      ) : null}
    </Stack>
  );
}
