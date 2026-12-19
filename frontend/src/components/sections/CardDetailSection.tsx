import type { LocalizedNotice } from '../../i18n/types';
import { useState } from 'react';
import { ActionIcon, Badge, Button, Divider, Group, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import {
  type CardDetail,
  type CardLocale,
  type CardLocaleCode,
  type CardPublicationSummary,
  type CardSummary,
  type MarketplaceReadinessReport,
  type MarketplaceStatus,
  type VersionGuard,
} from '../../api/client';
import { CardClarificationsPanel } from './CardClarificationsPanel';
import { CardMarketplacePanel } from './CardMarketplacePanel';
import { CardMediaOrganizePanel } from './CardMediaOrganizePanel';
import { CardReviewItemsPanel } from './CardReviewItemsPanel';
import { CardVersionsPanel } from './CardVersionsPanel';
import { ProductCardPreview } from './ProductCardPreview';
import { useCardDetailActions } from '../../hooks/useCardDetailActions';
import { humanizeCheckMessage } from '../../utils/humanizeCheckMessage';

interface CardDetailSectionProps {
  cardDetail: CardDetail;
  otherCards?: CardSummary[];
  onMergeCards?: (targetCardId: string) => Promise<void>;
  guard: VersionGuard;
  locale: CardLocaleCode;
  onLocaleChange: (locale: CardLocaleCode) => void;
  activeLocale: CardLocale | undefined;
  translatingLocales?: readonly CardLocaleCode[];
  busy: boolean;
  clarificationAnswers: Record<string, string>;
  onClarificationAnswerChange: (questionId: string, value: string) => void;
  onClarificationAnswerClear: (questionId: string) => void;
  requestText: string;
  onRequestTextChange: (value: string) => void;
  onCardAction: (
    action: () => Promise<unknown>,
    successMessage?: LocalizedNotice,
  ) => Promise<boolean | void> | void;
  onAfterReview?: (decision: 'APPROVED' | 'REJECTED') => void;
  onPreviousCard?: () => void;
  onNextCard?: () => void;
  cardPosition?: number;
  cardsTotal?: number;
  marketplaceStatus?: MarketplaceStatus | null;
  marketplacePublication?: CardPublicationSummary | null;
  marketplaceReadiness?: MarketplaceReadinessReport | null;
  marketplaceReadinessAcknowledged?: boolean;
  onMarketplaceReadinessDismiss?: () => void;
  onCheckMarketplaceReadiness?: () => void;
  onPublishToMarketplace?: () => void;
  onRefreshMarketplacePublication?: () => void;
  checkingMarketplaceReadiness?: boolean;
  publishingToMarketplace?: boolean;
  refreshingMarketplacePublication?: boolean;
}

export function CardDetailSection({
  cardDetail,
  otherCards = [],
  onMergeCards,
  guard,
  locale,
  onLocaleChange,
  activeLocale,
  translatingLocales = [],
  busy,
  clarificationAnswers,
  onClarificationAnswerChange,
  onClarificationAnswerClear,
  requestText,
  onRequestTextChange,
  onCardAction,
  onAfterReview,
  onPreviousCard,
  onNextCard,
  cardPosition,
  cardsTotal,
  marketplaceStatus = null,
  marketplacePublication = null,
  marketplaceReadiness = null,
  marketplaceReadinessAcknowledged = false,
  onMarketplaceReadinessDismiss,
  onCheckMarketplaceReadiness,
  onPublishToMarketplace,
  onRefreshMarketplacePublication,
  checkingMarketplaceReadiness = false,
  publishingToMarketplace = false,
  refreshingMarketplacePublication = false,
}: CardDetailSectionProps) {
  const { t } = useTranslation();
  const [isPreviewDirty, setIsPreviewDirty] = useState(false);
  const [prevCardId, setPrevCardId] = useState(cardDetail.card_id);

  if (prevCardId !== cardDetail.card_id) {
    setPrevCardId(cardDetail.card_id);
    setIsPreviewDirty(false);
  }

  const {
    activeAction,
    fxData,
    fxLoading,
    fxNotice,
    setFxNotice,
    uploadProgress,
    regeneratingFields,
    regeneratingAll,
    setRegeneratingAll,
    regeneratedField,
    dismissRegeneratedField,
    handleRefreshFx,
    runReview,
    handleSaveEdit,
    handleUploadPhotos,
    handleSetPrimaryPhoto,
    handleDeletePhoto,
    handleRegenerateField,
  } = useCardDetailActions({ cardDetail, guard, locale, onCardAction, onAfterReview });

  const isFieldRegenerating = regeneratingFields.length > 0;
  const globalBusy = (busy && !isFieldRegenerating) || regeneratingAll;

  const failedChecks = cardDetail.readiness.checks.filter((check) => !check.ok);
  const passedChecks = cardDetail.readiness.checks.filter((check) => check.ok);
  const showMarketSection = Boolean(
    onCheckMarketplaceReadiness ||
    onPublishToMarketplace ||
    marketplacePublication ||
    marketplaceReadiness,
  );
  const isApproved = cardDetail.approval_status === 'APPROVED';
  // Повторное одобрение не нужно, пока действует подтверждение текущей версии.
  const approveNotNeeded = isApproved && cardDetail.approval_current;
  // Отклонение уже отклонённой карточки ничего не меняет.
  const rejectNotNeeded = cardDetail.approval_status === 'REJECTED';

  return (
    <div className="mp-surface mp-card-detail">
      <Stack gap="lg">
        <ProductCardPreview
          cardDetail={cardDetail}
          locale={locale}
          onLocaleChange={onLocaleChange}
          activeLocale={activeLocale}
          translatingLocales={translatingLocales}
          busy={globalBusy}
          uploadProgress={uploadProgress}
          onPreviousCard={onPreviousCard}
          onNextCard={onNextCard}
          onDirtyChange={setIsPreviewDirty}
          onSaveEdit={handleSaveEdit}
          saving={activeAction === 'save'}
          onRegenerateField={handleRegenerateField}
          regeneratingFields={regeneratingFields}
          regeneratedField={regeneratedField}
          onDismissRegeneratedField={dismissRegeneratedField}
          afterDescription={
            <CardVersionsPanel
              cardId={cardDetail.card_id}
              cardVersion={cardDetail.version}
              cardDetail={cardDetail}
              guard={guard}
              locale={locale}
              busy={globalBusy}
              regeneratingAll={regeneratingAll}
              onRegeneratingAllChange={setRegeneratingAll}
              onCardAction={onCardAction}
            />
          }
          fxRates={fxData?.rates ?? null}
          fxBase={fxData?.base ?? null}
          fxLoading={fxLoading}
          fxNotice={fxNotice}
          onDismissFxNotice={() => setFxNotice(null)}
          onRefreshFx={(base) => {
            void handleRefreshFx(base);
          }}
          onUploadPhotos={handleUploadPhotos}
          onSetPrimaryPhoto={handleSetPrimaryPhoto}
          onDeletePhoto={handleDeletePhoto}
        />

        <CardMediaOrganizePanel
          cardId={cardDetail.card_id}
          media={cardDetail.media}
          otherCards={otherCards}
          busy={globalBusy}
          onCardAction={onCardAction}
          onMergeCards={onMergeCards}
        />

        <Divider />

        {/* Компактная сводка готовности к публикации */}
        <Stack gap="xs">
          <Group justify="space-between" align="center">
            <Text fw={600} size="sm">
              {t('readinessHeading')}
            </Text>
            <Badge color={cardDetail.readiness.ready ? 'teal' : 'yellow'} variant="light">
              {cardDetail.readiness.ready ? t('readinessReady') : t('readinessBlocked')}
            </Badge>
          </Group>
          {failedChecks.map((check) => (
            <Group key={check.code} gap="xs" wrap="nowrap" align="flex-start">
              <Text size="xs" c="red" fw={700} style={{ flexShrink: 0 }}>
                !
              </Text>
              <Text size="sm" c="red" style={{ minWidth: 0, overflowWrap: 'anywhere' }}>
                {humanizeCheckMessage(check.message || check.code, t)}
              </Text>
            </Group>
          ))}
          {passedChecks.length > 0 ? (
            <Group gap="xs" wrap="wrap">
              {passedChecks.map((check) => (
                <Badge key={check.code} color="teal" variant="light" size="xs">
                  ✓ {humanizeCheckMessage(check.message || check.code, t)}
                </Badge>
              ))}
            </Group>
          ) : null}
        </Stack>

        {showMarketSection ? (
          <CardMarketplacePanel
            isApproved={isApproved}
            busy={globalBusy}
            marketplaceStatus={marketplaceStatus}
            marketplacePublication={marketplacePublication}
            marketplaceReadiness={marketplaceReadiness}
            marketplaceReadinessAcknowledged={marketplaceReadinessAcknowledged}
            onMarketplaceReadinessDismiss={onMarketplaceReadinessDismiss}
            onCheckMarketplaceReadiness={onCheckMarketplaceReadiness}
            onPublishToMarketplace={onPublishToMarketplace}
            onRefreshMarketplacePublication={onRefreshMarketplacePublication}
            checkingMarketplaceReadiness={checkingMarketplaceReadiness}
            publishingToMarketplace={publishingToMarketplace}
            refreshingMarketplacePublication={refreshingMarketplacePublication}
          />
        ) : null}

        <CardReviewItemsPanel
          cardId={cardDetail.card_id}
          reviewItems={cardDetail.review_items}
          guard={guard}
          busy={globalBusy}
          onCardAction={onCardAction}
        />

        <CardClarificationsPanel
          cardId={cardDetail.card_id}
          clarifications={cardDetail.clarifications}
          clarificationAnswers={clarificationAnswers}
          onClarificationAnswerChange={onClarificationAnswerChange}
          onClarificationAnswerClear={onClarificationAnswerClear}
          requestText={requestText}
          onRequestTextChange={onRequestTextChange}
          busy={globalBusy}
          onCardAction={onCardAction}
        />
      </Stack>

      <div className="mp-card-review-section">
        <div className="mp-card-review-bar">
          <ActionIcon
            variant="subtle"
            color="gray"
            aria-label={t('previousCard')}
            disabled={globalBusy || isPreviewDirty || !onPreviousCard}
            onClick={onPreviousCard}
          >
            <svg className="mp-card-review-chevron" viewBox="0 0 8 12" aria-hidden="true">
              <path d="M6.5 1 1.5 6l5 5" />
            </svg>
          </ActionIcon>
          <Button
            className="mp-card-review-approve"
            size="sm"
            loading={activeAction === 'approve'}
            disabled={globalBusy || isPreviewDirty || approveNotNeeded}
            variant={isPreviewDirty ? 'default' : 'filled'}
            onClick={() => runReview('APPROVED')}
          >
            {t('approveCard')}
          </Button>
          <Button
            size="sm"
            color="red"
            variant="light"
            loading={activeAction === 'reject'}
            disabled={globalBusy || rejectNotNeeded}
            onClick={() => runReview('REJECTED')}
          >
            {t('rejectCard')}
          </Button>
          <ActionIcon
            variant="subtle"
            color="gray"
            aria-label={t('nextCard')}
            disabled={globalBusy || isPreviewDirty || !onNextCard}
            onClick={onNextCard}
          >
            <svg className="mp-card-review-chevron" viewBox="0 0 8 12" aria-hidden="true">
              <path d="M1.5 1 6.5 6l-5 5" />
            </svg>
          </ActionIcon>
        </div>
        {cardPosition != null && cardsTotal != null && cardsTotal > 0 ? (
          <Text className="mp-card-review-counter" size="xs" c="dimmed" ta="center">
            {cardPosition}/{cardsTotal}
          </Text>
        ) : null}
      </div>
    </div>
  );
}
