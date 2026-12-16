import { useEffect, useState } from 'react';
import { ActionIcon, Badge, Button, Divider, Group, Stack, Text } from '@mantine/core';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';

import {
  deleteCardMedia,
  editCard,
  fetchFxRates,
  refreshJobFxSnapshot,
  regenerateCard,
  reviewCard,
  uploadCardMedia,
  type CardDetail,
  type CardLocale,
  type CardLocaleCode,
  type CardPublicationSummary,
  type CardSummary,
  type FxRatesResponse,
  type MarketplaceReadinessReport,
  type MarketplaceStatus,
  type RegeneratableCardField,
  type VersionGuard,
} from '../../api/client';
import { STATUS_BANNER_LONG_MS, STATUS_BANNER_SHORT_MS } from '../StatusBanner';
import { CardClarificationsPanel } from './CardClarificationsPanel';
import { CardMarketplacePanel } from './CardMarketplacePanel';
import { CardMediaOrganizePanel } from './CardMediaOrganizePanel';
import { CardReviewItemsPanel } from './CardReviewItemsPanel';
import { CardVersionsPanel } from './CardVersionsPanel';
import { ProductCardPreview, type CardEditPatch } from './ProductCardPreview';

/** Заменяет сырые технические имена полей («title», «price» и т.п.) в текстах проверок. */
function humanizeCheckMessage(message: string, t: TFunction): string {
  const fieldMap: Record<string, string> = {
    title: t('factLabelTitle'),
    description: t('factLabelDescription'),
    price: t('factLabelPrice'),
    category: t('factLabelCategory'),
    sku: t('factLabelSku'),
    brand: t('factLabelBrand'),
  };
  return message.replace(/«([a-zA-Z_]+)»|"([a-zA-Z_]+)"|'([a-zA-Z_]+)'/g, (full, a, b, c) => {
    const key = String(a ?? b ?? c).toLowerCase();
    const label = fieldMap[key];
    return label ? `«${label}»` : full;
  });
}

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
    successMessage?: string,
  ) => Promise<boolean | void> | void;
  onAfterReview?: (decision: 'APPROVED' | 'REJECTED') => void;
  onPreviousCard?: () => void;
  onNextCard?: () => void;
  cardPosition?: number;
  cardsTotal?: number;
  marketplaceStatus?: MarketplaceStatus | null;
  marketplacePublication?: CardPublicationSummary | null;
  marketplaceReadiness?: MarketplaceReadinessReport | null;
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
  onCheckMarketplaceReadiness,
  onPublishToMarketplace,
  onRefreshMarketplacePublication,
  checkingMarketplaceReadiness = false,
  publishingToMarketplace = false,
  refreshingMarketplacePublication = false,
}: CardDetailSectionProps) {
  const { t } = useTranslation();
  const [uploadProgress, setUploadProgress] = useState<{ current: number; total: number } | null>(
    null,
  );
  const [fxData, setFxData] = useState<FxRatesResponse | null>(null);
  const [fxLoading, setFxLoading] = useState(false);
  const [fxNotice, setFxNotice] = useState<{
    tone: 'success' | 'error';
    message: string;
    durationMs: number;
  } | null>(null);
  const [regeneratingFields, setRegeneratingFields] = useState<RegeneratableCardField[]>([]);
  const [regeneratingAll, setRegeneratingAll] = useState(false);
  const [regeneratedField, setRegeneratedField] = useState<RegeneratableCardField | null>(null);
  const [isPreviewDirty, setIsPreviewDirty] = useState(false);
  const [activeAction, setActiveAction] = useState<'approve' | 'reject' | 'save' | null>(null);
  const [prevCardId, setPrevCardId] = useState(cardDetail.card_id);

  if (prevCardId !== cardDetail.card_id) {
    setPrevCardId(cardDetail.card_id);
    setIsPreviewDirty(false);
  }

  useEffect(() => {
    setRegeneratedField(null);
    setFxNotice(null);
    setActiveAction(null);
  }, [cardDetail.card_id]);

  useEffect(() => {
    if (!regeneratedField) {
      return undefined;
    }
    const timer = window.setTimeout(() => {
      setRegeneratedField(null);
    }, 4000);
    return () => window.clearTimeout(timer);
  }, [regeneratedField]);

  const cardPriceCurrency =
    typeof (cardDetail.payload?.price as { currency?: unknown } | undefined)?.currency === 'string'
      ? String((cardDetail.payload?.price as { currency?: string }).currency).toUpperCase()
      : 'RUB';

  useEffect(() => {
    let cancelled = false;
    void fetchFxRates(cardPriceCurrency)
      .then((data) => {
        if (!cancelled) {
          setFxData(data);
        }
      })
      .catch(() => {
        // Не блокируем карточку при недоступности курсов (например, в офлайне/тестах)
      });
    return () => {
      cancelled = true;
    };
  }, [cardDetail.card_id, cardPriceCurrency]);

  const handleRefreshFx = async (baseCurrency: string) => {
    setFxLoading(true);
    setFxNotice(null);
    try {
      const targetBase = (baseCurrency || cardPriceCurrency || 'RUB').toUpperCase();
      let snapshotResult: { new_versions: number; unchanged: number } | null = null;
      if (cardDetail.processing_job_id) {
        snapshotResult = await refreshJobFxSnapshot(cardDetail.processing_job_id);
        if (snapshotResult.new_versions > 0) {
          await onCardAction(async () => undefined);
        }
      }
      const fresh = await fetchFxRates(targetBase);
      setFxData(fresh);
      setFxNotice({
        tone: 'success',
        message: snapshotResult
          ? t('fxRefreshed', {
              newVersions: snapshotResult.new_versions,
              unchanged: snapshotResult.unchanged,
            })
          : t('fxRatesUpdated'),
        durationMs: snapshotResult ? STATUS_BANNER_LONG_MS : STATUS_BANNER_SHORT_MS,
      });
    } catch {
      setFxNotice({
        tone: 'error',
        message: t('fxRefreshError'),
        durationMs: STATUS_BANNER_SHORT_MS,
      });
    } finally {
      setFxLoading(false);
    }
  };

  const runReview = (decision: 'APPROVED' | 'REJECTED') => {
    setActiveAction(decision === 'APPROVED' ? 'approve' : 'reject');
    void (async () => {
      try {
        const ok = await onCardAction(async () => {
          await reviewCard(cardDetail.card_id, {
            ...guard,
            decision,
            locale,
          });
        });
        // После refresh/reload — иначе reload перезапишет уже выбранную следующую карточку.
        if (ok !== false) {
          onAfterReview?.(decision);
        }
      } finally {
        setActiveAction(null);
      }
    })();
  };

  const handleSaveEdit = async (patch: CardEditPatch): Promise<boolean> => {
    if (Object.keys(patch).length === 0) {
      return true;
    }
    setActiveAction('save');
    try {
      const result = await onCardAction(async () => {
        await editCard(cardDetail.card_id, {
          expected_version: guard.version,
          expected_fingerprint: guard.fingerprint,
          ...patch,
        });
      });
      return result !== false;
    } finally {
      setActiveAction(null);
    }
  };

  const handleUploadPhotos = (files: File[]) => {
    if (files.length === 0) {
      return;
    }
    void onCardAction(async () => {
      try {
        for (let index = 0; index < files.length; index += 1) {
          setUploadProgress({ current: index + 1, total: files.length });
          await uploadCardMedia(cardDetail.card_id, files[index]);
        }
      } finally {
        setUploadProgress(null);
      }
    }, t('mediaUploaded'));
  };

  const handleSetPrimaryPhoto = (mediaId: string) => {
    const excluded = cardDetail.media.filter((item) => item.is_excluded).map((item) => item.id);
    void onCardAction(async () => {
      await editCard(cardDetail.card_id, {
        expected_version: guard.version,
        expected_fingerprint: guard.fingerprint,
        media: { primary: mediaId, excluded },
      });
    }, t('mediaPrimaryUpdated'));
  };

  const handleDeletePhoto = (mediaId: string) => {
    void onCardAction(async () => {
      await deleteCardMedia(cardDetail.card_id, mediaId);
    }, t('mediaDeleted'));
  };

  const handleRegenerateField = (field: RegeneratableCardField) => {
    setRegeneratedField((current) => (current === field ? null : current));
    setRegeneratingFields((current) => (current.includes(field) ? current : [...current, field]));
    void Promise.resolve(
      onCardAction(async () => {
        await regenerateCard(cardDetail.card_id, {
          expected_version: guard.version,
          expected_fingerprint: guard.fingerprint,
          fields: [field],
          locale,
        });
      }),
    )
      .then((ok) => {
        if (ok) {
          setRegeneratedField(field);
        }
      })
      .finally(() => setRegeneratingFields((current) => current.filter((item) => item !== field)));
  };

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
            disabled={globalBusy || isPreviewDirty}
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
            disabled={globalBusy}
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
