import type { LocalizedNotice } from '../../i18n/types';
import { Badge, Button, Group, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import {
  acceptSuitableCandidates,
  decideFieldReview,
  type CardDetail,
  type VersionGuard,
} from '../../api/client';
import { useListPagination } from '../../hooks/useListPagination';
import { ListPagination } from '../ListPagination';

const REVIEW_ITEMS_PER_PAGE = 5;

interface CardReviewItemsPanelProps {
  cardId: string;
  reviewItems: CardDetail['review_items'];
  guard: VersionGuard;
  busy: boolean;
  onCardAction: (
    action: () => Promise<unknown>,
    successMessage?: LocalizedNotice,
  ) => Promise<boolean | void> | void;
}

function hasActionableCandidate(item: CardDetail['review_items'][number]): boolean {
  return Boolean(item.candidate_value?.trim());
}

/** Список предложений по улучшению полей карточки с пагинацией. */
export function CardReviewItemsPanel({
  cardId,
  reviewItems,
  guard,
  busy,
  onCardAction,
}: CardReviewItemsPanelProps) {
  const { t } = useTranslation();
  const actionableItems = reviewItems.filter(hasActionableCandidate);
  const pagination = useListPagination(actionableItems, REVIEW_ITEMS_PER_PAGE, cardId);

  if (actionableItems.length === 0) {
    return null;
  }

  return (
    <Stack gap="xs">
      <Group justify="space-between" align="center">
        <Text fw={600} size="sm">
          {t('enrichmentHeading')}
        </Text>
        <Button
          variant="default"
          size="xs"
          disabled={busy}
          onClick={() =>
            void onCardAction(async () => {
              await acceptSuitableCandidates(cardId, guard);
            })
          }
        >
          {t('acceptSuitable')}
        </Button>
      </Group>
      {pagination.pageItems.map((item) => (
        <Group
          key={item.id}
          justify="space-between"
          className="mp-surface-subtle"
          p="xs"
          wrap="wrap"
          gap="xs"
        >
          <Text size="sm" style={{ flex: 1, minWidth: 160 }}>
            {item.target_field}: {item.candidate_value}
          </Text>
          <Group gap="xs" wrap="nowrap">
            <Badge variant="light" color="gray" size="xs">
              {item.source_type ?? item.status}
            </Badge>
            <Button
              size="compact-xs"
              variant="light"
              color="teal"
              disabled={busy || item.status === 'ACCEPTED'}
              onClick={() =>
                void onCardAction(async () => {
                  await decideFieldReview(cardId, item.id, {
                    ...guard,
                    decision: 'ACCEPT',
                  });
                })
              }
            >
              {t('fieldReviewAccept')}
            </Button>
            <Button
              size="compact-xs"
              variant="light"
              color="red"
              disabled={busy || item.status === 'REJECTED'}
              onClick={() =>
                void onCardAction(async () => {
                  await decideFieldReview(cardId, item.id, {
                    ...guard,
                    decision: 'REJECT',
                  });
                })
              }
            >
              {t('fieldReviewReject')}
            </Button>
          </Group>
        </Group>
      ))}
      <ListPagination
        page={pagination.page}
        totalPages={pagination.totalPages}
        pageSize={pagination.pageSize}
        totalItems={pagination.totalItems}
        onChange={pagination.setPage}
        onPageSizeChange={pagination.setPageSize}
        ariaLabel={t('enrichmentHeading')}
      />
    </Stack>
  );
}
