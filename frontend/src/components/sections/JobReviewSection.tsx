import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Alert,
  Anchor,
  Badge,
  Button,
  Checkbox,
  Group,
  Progress,
  Stack,
  Text,
  Title,
} from '@mantine/core';
import { useTranslation } from 'react-i18next';

import { ListPagination } from '../ListPagination';

import type {
  BulkPublishResponse,
  CardPublicationSummary,
  CardSummary,
  JobProgress,
  MarketplaceStatus,
} from '../../api/client';
import {
  getApprovalStatusMeta,
  getPublicationStatusMeta,
  getWorkflowStatusMeta,
} from '../../utils/statusLabels';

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
  onCancelProcessing?: () => void;
  onAIDecision?: (decision: 'retry_ai' | 'deterministic') => void;
  marketplaceStatus?: MarketplaceStatus | null;
  publicationsByCard?: Record<string, CardPublicationSummary>;
  bulkPublishSummary?: BulkPublishResponse | null;
  onBulkPublish?: () => void;
  onDismissPublishSummary?: () => void;
  publishing?: boolean;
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
  onCancelProcessing,
  onAIDecision,
  marketplaceStatus = null,
  publicationsByCard = {},
  bulkPublishSummary = null,
  onBulkPublish,
  onDismissPublishSummary,
  publishing = false,
}: JobReviewSectionProps) {
  const { t } = useTranslation();
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(CARDS_PER_PAGE);
  const targetPercent = Math.max(0, Math.min(100, progress?.percent ?? 0));
  const [displayedPercent, setDisplayedPercent] = useState(0);
  const displayedPercentRef = useRef(displayedPercent);
  displayedPercentRef.current = displayedPercent;
  const currentJobId = progress?.job_id ?? null;
  const hasProgress = progress !== null;
  const prevJobIdRef = useRef<string | null>(currentJobId);

  useEffect(() => {
    let currentDisplayed = displayedPercentRef.current;
    if (prevJobIdRef.current !== currentJobId) {
      prevJobIdRef.current = currentJobId;
      currentDisplayed = 0;
      setDisplayedPercent(0);
    }
    if (!hasProgress) {
      setDisplayedPercent(0);
      return;
    }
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
  const isCancelled = progress?.workflow_status === 'CANCELLED';
  const isFinishedEmpty = Boolean(progress?.is_terminal) && cards.length === 0 && !isCancelled;
  const isWaitingCards = cards.length === 0 && !isFinishedEmpty;
  const totalPages = Math.max(1, Math.ceil(cards.length / pageSize));

  useEffect(() => {
    if (!activeCardId || cards.length === 0) {
      return;
    }
    const index = cards.findIndex((card) => card.card_id === activeCardId);
    if (index >= 0) {
      setPage(Math.floor(index / pageSize) + 1);
    }
  }, [activeCardId, cards, pageSize]);

  useEffect(() => {
    if (page > totalPages) {
      setPage(totalPages);
    }
  }, [page, totalPages]);

  const pageCards = useMemo(() => {
    const start = (page - 1) * pageSize;
    return cards.slice(start, start + pageSize);
  }, [cards, page, pageSize]);

  const selectedCount = cards.filter((card) => selectedIds.includes(card.card_id)).length;
  const allSelected = cards.length > 0 && selectedCount === cards.length;
  const someSelected = selectedCount > 0 && !allSelected;

  return (
    <div className="mp-surface" style={{ padding: '24px' }}>
      <Stack gap="md">
        <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
          <Group gap="sm" align="center" wrap="wrap">
            <Title order={2} size="h3">
              {isCancelled || isWaitingCards ? t('processingHeading') : t('reviewHeading')}
            </Title>
            {statusMeta ? (
              <Badge color={statusMeta.color} variant="light" size="md">
                {statusMeta.label}
              </Badge>
            ) : null}
          </Group>

          <Group gap="xs">
            {onCancelProcessing &&
            progress &&
            !progress.is_terminal &&
            [
              'AWAITING_UPLOAD',
              'SCANNING',
              'PROCESSING',
              'AWAITING_CLARIFICATION',
              'AWAITING_AI_DECISION',
            ].includes(progress.workflow_status) ? (
              <Button
                variant="light"
                color="red"
                size="xs"
                onClick={onCancelProcessing}
                disabled={busy}
              >
                {t('cancelProcessing')}
              </Button>
            ) : null}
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
        </Group>

        {progress && !progress.is_terminal ? (
          <Stack gap="xs">
            <Group justify="space-between" align="center">
              <Text size="sm" c="dimmed">
                {statusMeta?.description}
              </Text>
              <Text size="sm" fw={600}>
                {displayedPercent}%
              </Text>
            </Group>
            <Progress
              value={displayedPercent}
              animated={
                !progress.is_terminal && progress.workflow_status !== 'AWAITING_AI_DECISION'
              }
              size="md"
            />
            {(progress.cards_expected ?? 0) > 0 ? (
              <Text size="xs" c="dimmed">
                {t('cardCreationProgress', {
                  done: progress.cards_total,
                  total: progress.cards_expected ?? 0,
                })}
              </Text>
            ) : null}
            {progress.current_stage ? (
              <Text size="xs" c="dimmed">
                {t('currentProcessingStage', {
                  stage: t(
                    (
                      {
                        source_parse: 'stageSourceParse',
                        catalog_extract: 'stageCatalogExtract',
                        product_structuring: 'stageProductStructuring',
                        card_content: 'stageCardContent',
                      } as Record<string, string>
                    )[progress.current_stage] ?? 'processingHeading',
                  ),
                })}
              </Text>
            ) : null}
            {isWaitingCards && progress.workflow_status !== 'AWAITING_AI_DECISION' ? (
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

        {progress?.workflow_status === 'AWAITING_AI_DECISION' ? (
          <Alert color="yellow" variant="light" title={t('aiDecisionTitle')}>
            <Stack gap="sm">
              <Text size="sm">
                {t('aiDecisionDescription', { rounds: progress.ai_provider_rounds })}
              </Text>
              <Group gap="xs">
                <Button
                  size="xs"
                  variant="light"
                  disabled={busy}
                  onClick={() => onAIDecision?.('retry_ai')}
                >
                  {t('aiDecisionRetry')}
                </Button>
                <Button size="xs" disabled={busy} onClick={() => onAIDecision?.('deterministic')}>
                  {t('aiDecisionDeterministic')}
                </Button>
              </Group>
            </Stack>
          </Alert>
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

              <Group gap="xs" wrap="wrap">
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
                {onBulkPublish ? (
                  <Button
                    size="xs"
                    color="blue"
                    variant="light"
                    disabled={selectedIds.length === 0 || busy || publishing}
                    loading={publishing}
                    onClick={onBulkPublish}
                  >
                    {t('marketBulkPublish')}
                  </Button>
                ) : null}
              </Group>
            </Group>

            {marketplaceStatus ? (
              <Group gap="xs" align="center" wrap="wrap">
                <Badge
                  color={marketplaceStatus.connected ? 'teal' : 'gray'}
                  variant="light"
                  size="sm"
                >
                  {marketplaceStatus.connected ? t('marketConnected') : t('marketDisconnected')}
                </Badge>
                {marketplaceStatus.connected ? (
                  <>
                    <Text size="xs" c="dimmed">
                      {marketplaceStatus.currency}
                    </Text>
                    {marketplaceStatus.store_url ? (
                      <Anchor
                        href={marketplaceStatus.store_url}
                        target="_blank"
                        rel="noreferrer"
                        size="xs"
                      >
                        {t('marketOpenStore')}
                      </Anchor>
                    ) : null}
                  </>
                ) : (
                  <Text size="xs" c="dimmed">
                    {t('marketDisconnectedHint')}
                  </Text>
                )}
              </Group>
            ) : null}

            {bulkPublishSummary ? (
              <Alert
                color={
                  bulkPublishSummary.failed > 0
                    ? 'red'
                    : bulkPublishSummary.unconfirmed > 0
                      ? 'yellow'
                      : 'teal'
                }
                variant="light"
                title={t('marketBulkSummaryTitle')}
                withCloseButton={Boolean(onDismissPublishSummary)}
                onClose={onDismissPublishSummary}
              >
                <Stack gap="xs">
                  <Text size="xs" fw={500}>
                    {t('marketBulkSummaryCounts', {
                      total: bulkPublishSummary.total,
                      published: bulkPublishSummary.published,
                      unconfirmed: bulkPublishSummary.unconfirmed,
                      failed: bulkPublishSummary.failed,
                    })}
                  </Text>
                  {bulkPublishSummary.results.map((item) => {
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
                            <Anchor
                              href={item.listing_url}
                              target="_blank"
                              rel="noreferrer"
                              size="xs"
                            >
                              {item.listing_id
                                ? `#${item.listing_id} · ${t('marketOpenListing')}`
                                : t('marketOpenListing')}
                            </Anchor>
                          ) : null}
                          {item.admin_url ? (
                            <Anchor
                              href={item.admin_url}
                              target="_blank"
                              rel="noreferrer"
                              size="xs"
                            >
                              {t('marketOpenAdmin')}
                            </Anchor>
                          ) : null}
                        </Group>
                      </Group>
                    );
                  })}
                </Stack>
              </Alert>
            ) : null}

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
                const publication = publicationsByCard[card.card_id];
                const pubMeta = publication
                  ? getPublicationStatusMeta(publication.status, t)
                  : null;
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

                    <Group gap="xs" style={{ flexShrink: 0 }} wrap="nowrap">
                      {pubMeta ? (
                        <Badge color={pubMeta.color} variant="light" size="sm">
                          {pubMeta.label}
                        </Badge>
                      ) : null}
                      {publication?.listing_url ? (
                        <Anchor
                          href={publication.listing_url}
                          target="_blank"
                          rel="noreferrer"
                          size="xs"
                          onClick={(event) => event.stopPropagation()}
                        >
                          {t('marketOpenListing')}
                        </Anchor>
                      ) : null}
                      <Badge
                        color={approval.color}
                        variant="light"
                        size="sm"
                        style={{ flexShrink: 0 }}
                      >
                        {approval.label}
                      </Badge>
                    </Group>
                  </Group>
                );
              })}
            </Stack>

            <ListPagination
              page={page}
              totalPages={totalPages}
              pageSize={pageSize}
              totalItems={cards.length}
              onChange={setPage}
              onPageSizeChange={(nextSize) => {
                setPageSize(nextSize);
                setPage(1);
              }}
              size="sm"
              ariaLabel={t('cardsListLabel')}
            />
          </Stack>
        ) : isCancelled ? (
          <Alert color="gray" variant="light">
            {t('wfCancelledDesc')}
          </Alert>
        ) : isFinishedEmpty ? (
          <Alert color="yellow" variant="light">
            {t('reviewNoCardsFound')}
          </Alert>
        ) : !progress ? (
          <Text size="sm" c="dimmed">
            {t('reviewEmpty')}
          </Text>
        ) : null}
      </Stack>
    </div>
  );
}
