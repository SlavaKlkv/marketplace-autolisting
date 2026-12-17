import { useEffect, useId, useMemo, useState } from 'react';
import {
  Anchor,
  Badge,
  Button,
  Checkbox,
  Collapse,
  Group,
  Stack,
  Text,
  Tooltip,
} from '@mantine/core';
import { useTranslation } from 'react-i18next';

import { ListPagination } from '../ListPagination';
import { STATUS_BANNER_LONG_MS, StatusBanner } from '../StatusBanner';
import { BulkEditModal } from './BulkEditModal';
import { BulkPublishSummaryAlert } from './BulkPublishSummaryAlert';
import { JobReviewLiveProgressHeader } from './JobReviewLiveProgressHeader';
import type { JobProgressPendingAction } from './JobProgressHeader';
import { useOptionalJobWorkspace } from '../../hooks/useJobWorkspace';
import { useProductCardMeta } from './productCard/useProductCardMeta';
import { JobToolsPanel } from './JobToolsPanel';

import {
  type BulkPublishResponse,
  type CardPublicationSummary,
  type CardSummary,
  type JobProgress,
  type MarketplaceStatus,
} from '../../api/client';
import { ChevronIcon } from '../ChevronIcon';
import { getApprovalStatusMeta, getPublicationStatusMeta } from '../../utils/statusLabels';
import { countSelectedCards, pageForCard } from '../../utils/cardSelection';
import { TruncatedText } from '../TruncatedText';
import { formatMoneyAmount } from '../../utils/moneyAmount';

const CARDS_PER_PAGE = 10;

interface JobReviewSectionProps {
  /** Override for tests; live updates use JobWorkspace context when omitted. */
  progress?: JobProgress | null;
  cards: CardSummary[];
  selectedIds: string[];
  onToggleSelection: (cardId: string, checked: boolean) => void;
  onToggleAllSelection: (checked: boolean) => void;
  activeCardId: string | null;
  onOpenCard: (cardId: string) => void;
  busy: boolean;
  onBulkReview: (decision: 'APPROVED' | 'REJECTED') => void;
  onPauseProcessing?: () => void;
  onResumeProcessing?: () => void;
  onStopProcessing?: () => void;
  onCancelProcessing?: () => void;
  onSkipFileRetries?: () => void;
  onAIDecision?: (decision: 'retry_ai' | 'deterministic') => void;
  pendingAction?: JobProgressPendingAction | null;
  marketplaceStatus?: MarketplaceStatus | null;
  publicationsByCard?: Record<string, CardPublicationSummary>;
  bulkPublishSummary?: BulkPublishResponse | null;
  onBulkPublish?: () => void;
  onDismissPublishSummary?: () => void;
  bulkPublishing?: boolean;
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
  onPauseProcessing,
  onResumeProcessing,
  onStopProcessing,
  onCancelProcessing,
  onSkipFileRetries,
  onAIDecision,
  pendingAction = null,
  marketplaceStatus = null,
  publicationsByCard = {},
  bulkPublishSummary = null,
  onBulkPublish,
  onDismissPublishSummary,
  bulkPublishing = false,
  onJobUpdated,
}: JobReviewSectionProps) {
  const { t } = useTranslation();
  const { minorUnitsByCode } = useProductCardMeta();
  const workspace = useOptionalJobWorkspace();
  const structuralProgress = progress !== undefined ? progress : (workspace?.progress ?? null);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(CARDS_PER_PAGE);
  const [cardsCollapsed, setCardsCollapsed] = useState(false);
  const [bulkEditOpen, setBulkEditOpen] = useState(false);
  const [bulkEditStatus, setBulkEditStatus] = useState<{ key: string; count?: number } | null>(
    null,
  );
  const cardsRegionId = useId();
  const currentJobId = structuralProgress?.job_id ?? null;
  const isTerminal = structuralProgress?.is_terminal ?? false;
  const qualityDataSignature = useMemo(() => {
    const progressPart = structuralProgress
      ? [
          structuralProgress.workflow_status,
          structuralProgress.processing_outcome,
          structuralProgress.stages_succeeded,
          structuralProgress.stages_failed,
          structuralProgress.stages_running,
          structuralProgress.cards_total,
          structuralProgress.cards_approved,
          structuralProgress.is_terminal ? '1' : '0',
          structuralProgress.ai_provider_rounds ?? 0,
        ].join(':')
      : '';
    const cardsPart = cards
      .map((card) => `${card.card_id}:${card.approval_status}:${card.version}`)
      .join(',');
    return `${progressPart}|${cardsPart}`;
  }, [structuralProgress, cards]);

  const approvedCount = cards.filter((card) => card.approval_status === 'APPROVED').length;
  const isCancelled = structuralProgress?.workflow_status === 'CANCELLED';
  const isFinishedEmpty =
    Boolean(structuralProgress?.is_terminal) && cards.length === 0 && !isCancelled;
  const isWaitingCards = cards.length === 0 && !isFinishedEmpty;
  const totalPages = Math.max(1, Math.ceil(cards.length / pageSize));

  useEffect(() => {
    if (!activeCardId || cards.length === 0) {
      return;
    }
    setPage(pageForCard(cards, activeCardId, pageSize));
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

  const selectedCount = countSelectedCards(cards, selectedIds);
  const allSelected = cards.length > 0 && selectedCount === cards.length;
  const someSelected = selectedCount > 0 && !allSelected;
  const marketDisconnected = marketplaceStatus?.connected === false;

  return (
    <div className="mp-surface" style={{ padding: '24px' }}>
      <Stack gap="md">
        <JobReviewLiveProgressHeader
          progressOverride={progress}
          cardsCount={cards.length}
          isCancelled={isCancelled}
          isWaitingCards={isWaitingCards}
          busy={busy}
          pendingAction={pendingAction}
          onPauseProcessing={onPauseProcessing}
          onResumeProcessing={onResumeProcessing}
          onStopProcessing={onStopProcessing}
          onCancelProcessing={onCancelProcessing}
          onSkipFileRetries={onSkipFileRetries}
          onAIDecision={onAIDecision}
        />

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
                <Button
                  size="xs"
                  variant="default"
                  disabled={selectedIds.length < 2 || busy}
                  onClick={() => setBulkEditOpen(true)}
                >
                  {t('bulkEdit')}
                </Button>
                {onBulkPublish ? (
                  <Tooltip label={t('marketDisconnectedHint')} disabled={!marketDisconnected}>
                    <span title={marketDisconnected ? t('marketDisconnectedHint') : undefined}>
                      <Button
                        size="xs"
                        color="blue"
                        variant="light"
                        disabled={
                          selectedIds.length === 0 || busy || bulkPublishing || marketDisconnected
                        }
                        loading={bulkPublishing}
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
              <BulkPublishSummaryAlert
                summary={bulkPublishSummary}
                onDismiss={onDismissPublishSummary}
              />
            ) : null}

            <Group justify="space-between" align="center" wrap="nowrap" px="sm" py={2}>
              <Checkbox
                size="sm"
                label={t('selectAllCards')}
                checked={allSelected}
                indeterminate={someSelected}
                disabled={busy}
                onChange={(event) => onToggleAllSelection(event.currentTarget.checked)}
              />
              <Button
                type="button"
                variant="subtle"
                size="xs"
                color="gray"
                aria-expanded={!cardsCollapsed}
                aria-controls={cardsRegionId}
                rightSection={<ChevronIcon size={14} opened={!cardsCollapsed} />}
                onClick={(event) => {
                  if (!cardsCollapsed) {
                    event.currentTarget.blur();
                  }
                  setCardsCollapsed((prev) => !prev);
                }}
              >
                {cardsCollapsed ? t('expandCardsList') : t('collapseCardsList')}
              </Button>
            </Group>

            <Collapse in={!cardsCollapsed} id={cardsRegionId}>
              <Stack gap="sm">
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
                            <TruncatedText size="sm" fw={500}>
                              {card.title ?? t('cardUntitled')}
                            </TruncatedText>
                            <Text size="xs" c="dimmed">
                              {card.price
                                ? `${formatMoneyAmount(card.price.amount, card.price.currency, minorUnitsByCode)} ${card.price.currency}`
                                : `${t('priceAmountLabel')}: ${t('priceAmountPlaceholder')}`}
                            </Text>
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
            </Collapse>
          </Stack>
        ) : isCancelled ? (
          <StatusBanner
            tone="neutral"
            message={t('wfCancelledDesc')}
            durationMs={STATUS_BANNER_LONG_MS}
            resetKey={`${currentJobId ?? 'cancelled'}-cancelled`}
          />
        ) : isFinishedEmpty && (structuralProgress?.cards_total ?? 0) > 0 ? (
          <StatusBanner
            tone="warning"
            message={t('cardsLoadFailed')}
            durationMs={null}
            dismissible={false}
            resetKey={`${currentJobId ?? 'cards'}-missing`}
          >
            <Group gap="xs" mt="xs">
              <Button
                size="xs"
                variant="default"
                loading={busy}
                disabled={busy}
                onClick={() => onJobUpdated?.()}
              >
                {t('cardsReload')}
              </Button>
            </Group>
          </StatusBanner>
        ) : isFinishedEmpty ? (
          <StatusBanner
            tone="warning"
            message={t('reviewNoCardsFound')}
            durationMs={STATUS_BANNER_LONG_MS}
            resetKey={`${currentJobId ?? 'empty'}-empty`}
          />
        ) : !structuralProgress ? (
          <Text size="sm" c="dimmed">
            {t('reviewEmpty')}
          </Text>
        ) : null}

        {currentJobId ? (
          <JobToolsPanel
            jobId={currentJobId}
            isTerminal={isTerminal}
            busy={busy}
            dataSignature={qualityDataSignature}
            onJobUpdated={onJobUpdated}
          />
        ) : null}
      </Stack>
      <BulkEditModal
        opened={bulkEditOpen}
        selectedIds={selectedIds}
        cardTitles={Object.fromEntries(cards.map((c) => [c.card_id, c.title ?? '']))}
        onClose={() => setBulkEditOpen(false)}
        onApplied={(count) => {
          setBulkEditStatus({ key: 'bulkEditApplied', count });
          onJobUpdated?.();
        }}
        onCancelled={() => setBulkEditStatus({ key: 'bulkEditCancelled' })}
      />
      {bulkEditStatus ? (
        <StatusBanner
          message={t(bulkEditStatus.key, { count: bulkEditStatus.count })}
          floating
          onDismiss={() => setBulkEditStatus(null)}
        />
      ) : null}
    </div>
  );
}
