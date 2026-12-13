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
  Tooltip,
} from '@mantine/core';
import { useTranslation } from 'react-i18next';

import { ListPagination } from '../ListPagination';
import { JobToolsPanel } from './JobToolsPanel';

import {
  type BulkPublishResponse,
  type CardPublicationSummary,
  type CardSummary,
  type JobProgress,
  type MarketplaceStatus,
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
  onCancelProcessing?: () => void;
  onSkipFileRetries?: () => void;
  onAIDecision?: (decision: 'retry_ai' | 'deterministic') => void;
  marketplaceStatus?: MarketplaceStatus | null;
  publicationsByCard?: Record<string, CardPublicationSummary>;
  bulkPublishSummary?: BulkPublishResponse | null;
  onBulkPublish?: () => void;
  onDismissPublishSummary?: () => void;
  publishing?: boolean;
  onJobUpdated?: () => void;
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
  onCancelProcessing,
  onSkipFileRetries,
  onAIDecision,
  marketplaceStatus = null,
  publicationsByCard = {},
  bulkPublishSummary = null,
  onBulkPublish,
  onDismissPublishSummary,
  publishing = false,
  onJobUpdated,
}: JobReviewSectionProps) {
  const { t } = useTranslation();
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(CARDS_PER_PAGE);
  const currentJobId = progress?.job_id ?? null;
  const cardsExpected = progress?.cards_expected ?? 0;
  const creatingCards = ['GENERATING_CARDS', 'AWAITING_AI_DECISION'].includes(
    progress?.workflow_status ?? '',
  );
  const targetPercent =
    creatingCards && cardsExpected > 0
      ? Math.min(100, Math.round((100 * (progress?.cards_total ?? 0)) / cardsExpected))
      : Math.max(0, Math.min(100, progress?.percent ?? 0));
  const hasProgress = progress !== null;
  const isTerminal = progress?.is_terminal ?? false;
  const [displayedPercent, setDisplayedPercent] = useState(targetPercent);
  const displayedPercentRef = useRef(displayedPercent);
  displayedPercentRef.current = displayedPercent;
  const previousJobIdRef = useRef(progress?.job_id ?? null);

  useEffect(() => {
    const jobId = progress?.job_id ?? null;
    if (previousJobIdRef.current !== jobId) {
      previousJobIdRef.current = jobId;
      setDisplayedPercent(targetPercent);
      return;
    }
    const currentPercent = displayedPercentRef.current;
    if (currentPercent >= targetPercent || !hasProgress || isTerminal) {
      setDisplayedPercent(targetPercent);
      return;
    }
    const delay = Math.max(25, Math.min(80, Math.floor(600 / (targetPercent - currentPercent))));
    const timer = window.setInterval(() => {
      setDisplayedPercent((current) => {
        if (current >= targetPercent) {
          window.clearInterval(timer);
          return targetPercent;
        }
        return current + 1;
      });
    }, delay);
    return () => window.clearInterval(timer);
  }, [progress?.job_id, isTerminal, hasProgress, targetPercent]);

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
  const marketDisconnected = marketplaceStatus?.connected === false;

  return (
    <div className="mp-surface" style={{ padding: '24px' }}>
      <Stack gap="md">
        <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
          <Group gap="sm" align="center" wrap="wrap">
            <Title order={2} size="h3">
              {progress?.workflow_status === 'RETRYING_FILES'
                ? t('retryFilesHeading')
                : creatingCards
                  ? t('cardProgress')
                  : progress?.workflow_status === 'MATCHING'
                    ? t('matchingProducts')
                    : isCancelled || isWaitingCards
                      ? t('processingHeading')
                      : t('reviewHeading')}
            </Title>
            {statusMeta ? (
              <Badge color={statusMeta.color} variant="light" size="md">
                {statusMeta.label}
              </Badge>
            ) : null}
          </Group>

          <Group gap="xs">
            {progress?.workflow_status === 'RETRYING_FILES' && onSkipFileRetries ? (
              <Button variant="light" size="xs" disabled={busy} onClick={onSkipFileRetries}>
                {t('skipFileRetries')}
              </Button>
            ) : null}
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
          </Group>
        </Group>

        {progress?.processing_outcome === 'COMPLETED_WITH_ERRORS' && cards.length > 0 ? (
          <Alert color="yellow">{t('incompleteSources')}</Alert>
        ) : null}

        {progress && !progress.is_terminal ? (
          <Stack gap="xs">
            <Group justify="space-between" align="center">
              <Text size="sm" c="dimmed">
                {statusMeta?.description}
              </Text>
              <Text size="sm" fw={600}>
                {creatingCards
                  ? t('cardProgress')
                  : progress.workflow_status === 'RETRYING_FILES'
                    ? t('retryFilesProgress')
                    : t('fileProgress')}
                : {displayedPercent}%
              </Text>
            </Group>
            <Progress
              value={displayedPercent}
              animated={
                !progress.is_terminal && progress.workflow_status !== 'AWAITING_AI_DECISION'
              }
              size="md"
            />
            {creatingCards && (progress.cards_expected ?? 0) > 0 ? (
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
                {progress.workflow_status === 'RETRYING_FILES' ? (
                  <Text size="xs" c="dimmed">
                    {t('retryFilesHint', {
                      round: progress.file_round ?? 2,
                      max: progress.max_file_rounds ?? 3,
                      done: progress.retry_files_done ?? 0,
                      total: progress.retry_files_total ?? 0,
                    })}
                  </Text>
                ) : (progress.files_total ?? 0) > 0 ? (
                  <Text size="xs" c="dimmed">
                    {t('processingStageHint', {
                      done: progress.files_done ?? 0,
                      total: progress.files_total ?? 0,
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
                  <Tooltip label={t('marketDisconnectedHint')} disabled={!marketDisconnected}>
                    <span title={marketDisconnected ? t('marketDisconnectedHint') : undefined}>
                      <Button
                        size="xs"
                        color="blue"
                        variant="light"
                        disabled={
                          selectedIds.length === 0 || busy || publishing || marketDisconnected
                        }
                        loading={publishing}
                        title={marketDisconnected ? t('marketDisconnectedHint') : undefined}
                        onClick={onBulkPublish}
                      >
                        {t('marketBulkPublish')}
                      </Button>
                    </span>
                  </Tooltip>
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

            <div className="mp-cards-grid">
              {pageCards.map((card) => {
                const approval = getApprovalStatusMeta(card.approval_status, t);
                const publication = publicationsByCard[card.card_id];
                const pubMeta = publication
                  ? getPublicationStatusMeta(publication.status, t)
                  : null;
                const isActive = activeCardId === card.card_id;
                return (
                  <Stack
                    key={card.card_id}
                    role="button"
                    tabIndex={0}
                    aria-current={isActive ? 'true' : undefined}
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
                    <Group gap="sm" wrap="nowrap" style={{ minWidth: 0, width: '100%' }}>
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

                    <Group gap="xs" wrap="wrap" style={{ minWidth: 0, paddingLeft: 36 }}>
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
                  </Stack>
                );
              })}
            </div>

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

        {currentJobId ? (
          <JobToolsPanel
            jobId={currentJobId}
            isTerminal={isTerminal}
            busy={busy}
            onJobUpdated={onJobUpdated}
          />
        ) : null}
      </Stack>
    </div>
  );
}
