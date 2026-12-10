import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Badge,
  Button,
  Checkbox,
  Group,
  Pagination,
  Progress,
  Stack,
  Text,
  Title,
} from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { CardSummary, JobProgress } from '../../api/client';
import { getApprovalStatusMeta, getWorkflowStatusMeta } from '../../utils/statusLabels';

const CARDS_PER_PAGE = 10;

interface JobReviewSectionProps {
  progress: JobProgress | null;
  cards: CardSummary[];
  selectedIds: string[];
  onToggleSelection: (cardId: string, checked: boolean) => void;
  onToggleAllSelection: (checked: boolean) => void;
  activeCardId: string | null;
  onOpenCard: (cardId: string) => void;
  busy: boolean;
  onBulkReview: (decision: 'APPROVED' | 'REJECTED') => void;
  onResetWorkspace: () => void;
}

export function JobReviewSection({
  progress,
  cards,
  selectedIds,
  onToggleSelection,
  onToggleAllSelection,
  activeCardId,
  onOpenCard,
  busy,
  onBulkReview,
  onResetWorkspace,
}: JobReviewSectionProps) {
  const { t } = useTranslation();
  const [page, setPage] = useState(1);
  const targetPercent = Math.max(0, Math.min(100, progress?.percent ?? 0));
  const [displayedPercent, setDisplayedPercent] = useState(targetPercent);
  const displayedPercentRef = useRef(displayedPercent);
  displayedPercentRef.current = displayedPercent;
  const currentJobId = progress?.job_id ?? null;
  const hasProgress = progress !== null;
  const prevJobIdRef = useRef<string | null>(currentJobId);

  useEffect(() => {
    if (prevJobIdRef.current !== currentJobId) {
      prevJobIdRef.current = currentJobId;
      setDisplayedPercent(targetPercent);
      return;
    }
    if (!hasProgress) {
      setDisplayedPercent(0);
      return;
    }
    const currentDisplayed = displayedPercentRef.current;
    if (currentDisplayed === targetPercent) {
      return;
    }
    if (currentDisplayed > targetPercent) {
      setDisplayedPercent(targetPercent);
      return;
    }
    // Плавно догоняем подтверждённый бэкендом процент по +1%, не забегая вперёд.
    const diff = targetPercent - currentDisplayed;
    const stepDelayMs = Math.max(25, Math.min(80, Math.floor(600 / diff)));
    const timer = window.setInterval(() => {
      setDisplayedPercent((current) => {
        if (current >= targetPercent) {
          window.clearInterval(timer);
          return targetPercent;
        }
        return current + 1;
      });
    }, stepDelayMs);
    return () => window.clearInterval(timer);
  }, [currentJobId, hasProgress, targetPercent]);

  const statusMeta = progress ? getWorkflowStatusMeta(progress.workflow_status, t) : null;
  const approvedCount = cards.filter((card) => card.approval_status === 'APPROVED').length;
  const isWaitingCards = cards.length === 0;
  const totalPages = Math.max(1, Math.ceil(cards.length / CARDS_PER_PAGE));

  useEffect(() => {
    if (!activeCardId || cards.length === 0) {
      return;
    }
    const index = cards.findIndex((card) => card.card_id === activeCardId);
    if (index >= 0) {
      setPage(Math.floor(index / CARDS_PER_PAGE) + 1);
    }
  }, [activeCardId, cards]);

  useEffect(() => {
    if (page > totalPages) {
      setPage(totalPages);
    }
  }, [page, totalPages]);

  const pageCards = useMemo(() => {
    const start = (page - 1) * CARDS_PER_PAGE;
    return cards.slice(start, start + CARDS_PER_PAGE);
  }, [cards, page]);

  const selectedCount = cards.filter((card) => selectedIds.includes(card.card_id)).length;
  const allSelected = cards.length > 0 && selectedCount === cards.length;
  const someSelected = selectedCount > 0 && !allSelected;

  return (
    <div className="mp-surface" style={{ padding: '24px' }}>
      <Stack gap="md">
        <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
          <Group gap="sm" align="center" wrap="wrap">
            <Title order={2} size="h3">
              {isWaitingCards ? t('processingHeading') : t('reviewHeading')}
            </Title>
            {statusMeta ? (
              <Badge color={statusMeta.color} variant="light" size="md">
                {statusMeta.label}
              </Badge>
            ) : null}
          </Group>

          <Button
            variant="subtle"
            color="gray"
            size="xs"
            onClick={onResetWorkspace}
            disabled={busy}
          >
            {t('uploadNewCatalog')}
          </Button>
        </Group>

        {progress && (!progress.is_terminal || isWaitingCards) ? (
          <Stack gap="xs">
            <Group justify="space-between" align="center">
              <Text size="sm" c="dimmed">
                {statusMeta?.description}
              </Text>
              <Text size="sm" fw={600}>
                {displayedPercent}%
              </Text>
            </Group>
            <Progress value={displayedPercent} animated={!progress.is_terminal} size="md" />
            {isWaitingCards ? (
              <Group justify="space-between" align="center" wrap="wrap">
                <Text size="xs" c="dimmed">
                  {t('reviewWaitingCards')}
                </Text>
                {progress.stages_total > 0 ? (
                  <Text size="xs" c="dimmed">
                    {t('processingStageHint', {
                      done: progress.stages_succeeded,
                      total: progress.stages_total,
                    })}
                  </Text>
                ) : null}
              </Group>
            ) : null}
          </Stack>
        ) : null}

        {cards.length > 0 ? (
          <Stack gap="sm">
            <Group justify="space-between" align="center" wrap="wrap" gap="sm">
              <Stack gap={2}>
                <Text fw={600} size="sm">
                  {t('cardsListLabel')}
                </Text>
                <Text size="xs" c="dimmed">
                  {t('cardsSummaryLine', { total: cards.length, approved: approvedCount })}
                </Text>
              </Stack>

              <Group gap="xs">
                <Button
                  size="xs"
                  disabled={selectedIds.length === 0 || busy}
                  onClick={() => onBulkReview('APPROVED')}
                >
                  {t('bulkApprove')}
                </Button>
                <Button
                  size="xs"
                  color="red"
                  variant="light"
                  disabled={selectedIds.length === 0 || busy}
                  onClick={() => onBulkReview('REJECTED')}
                >
                  {t('bulkReject')}
                </Button>
              </Group>
            </Group>

            <Group px="sm" py={2}>
              <Checkbox
                size="sm"
                label={t('selectAllCards')}
                checked={allSelected}
                indeterminate={someSelected}
                disabled={busy}
                onChange={(event) => onToggleAllSelection(event.currentTarget.checked)}
              />
            </Group>

            <Stack gap="xs">
              {pageCards.map((card) => {
                const approval = getApprovalStatusMeta(card.approval_status, t);
                const isActive = activeCardId === card.card_id;
                return (
                  <Group
                    key={card.card_id}
                    role="button"
                    tabIndex={0}
                    aria-current={isActive ? 'true' : undefined}
                    justify="space-between"
                    wrap="nowrap"
                    gap="sm"
                    p="sm"
                    className="mp-surface-subtle mp-surface-clickable"
                    style={isActive ? { borderColor: 'var(--accent)' } : undefined}
                    onClick={() => onOpenCard(card.card_id)}
                    onKeyDown={(event) => {
                      if (
                        event.target === event.currentTarget &&
                        (event.key === 'Enter' || event.key === ' ')
                      ) {
                        event.preventDefault();
                        onOpenCard(card.card_id);
                      }
                    }}
                  >
                    <Group gap="sm" wrap="nowrap" style={{ minWidth: 0, flex: 1 }}>
                      <div onClick={(event) => event.stopPropagation()}>
                        <Checkbox
                          aria-label={card.title ?? t('cardUntitled')}
                          checked={selectedIds.includes(card.card_id)}
                          onChange={(event) =>
                            onToggleSelection(card.card_id, event.currentTarget.checked)
                          }
                        />
                      </div>
                      <Stack gap={2} style={{ minWidth: 0, flex: 1 }}>
                        <Text size="sm" fw={500} truncate>
                          {card.title ?? t('cardUntitled')}
                        </Text>
                        {card.price ? (
                          <Text size="xs" c="dimmed">
                            {card.price.amount} {card.price.currency}
                          </Text>
                        ) : null}
                      </Stack>
                    </Group>

                    <Badge
                      color={approval.color}
                      variant="light"
                      size="sm"
                      style={{ flexShrink: 0 }}
                    >
                      {approval.label}
                    </Badge>
                  </Group>
                );
              })}
            </Stack>

            {totalPages > 1 ? (
              <Group justify="space-between" align="center" wrap="wrap">
                <Text size="xs" c="dimmed">
                  {t('cardsPaginationLabel', {
                    page,
                    total: totalPages,
                    perPage: CARDS_PER_PAGE,
                  })}
                </Text>
                <Pagination
                  total={totalPages}
                  value={page}
                  onChange={setPage}
                  size="sm"
                  aria-label={t('cardsListLabel')}
                />
              </Group>
            ) : null}
          </Stack>
        ) : !progress ? (
          <Text size="sm" c="dimmed">
            {t('reviewEmpty')}
          </Text>
        ) : null}
      </Stack>
    </div>
  );
}
