import { useEffect, useState } from 'react';
import {
  Alert,
  Anchor,
  Badge,
  Button,
  Collapse,
  Divider,
  Group,
  Image,
  Select,
  Stack,
  Text,
  TextInput,
  Textarea,
  Tooltip,
} from '@mantine/core';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';

import {
  acceptSuitableCandidates,
  answerClarification,
  decideFieldReview,
  deleteCardMedia,
  editCard,
  fetchCardVersions,
  fetchFxRates,
  moveCardMedia,
  refreshJobFxSnapshot,
  regenerateCard,
  reviewCard,
  sendUserRequest,
  uploadCardMedia,
  type CardDetail,
  type CardSummary,
  type CardLocale,
  type CardLocaleCode,
  type CardPublicationSummary,
  type CardVersion,
  type FxRatesResponse,
  type MarketplaceReadinessReport,
  type MarketplaceStatus,
  type VersionGuard,
} from '../../api/client';
import { ListPagination } from '../ListPagination';
import { useListPagination } from '../../hooks/useListPagination';
import { getPublicationStatusMeta } from '../../utils/statusLabels';
import { ProductCardPreview, type CardEditPatch } from './ProductCardPreview';

const REVIEW_ITEMS_PER_PAGE = 5;
const CLARIFICATIONS_PER_PAGE = 5;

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
  marketplaceStatus?: MarketplaceStatus | null;
  marketplacePublication?: CardPublicationSummary | null;
  marketplaceReadiness?: MarketplaceReadinessReport | null;
  onCheckMarketplaceReadiness?: () => void;
  onPublishToMarketplace?: () => void;
  onRefreshMarketplacePublication?: () => void;
  publishingMarketplace?: boolean;
}

export function CardDetailSection({
  cardDetail,
  otherCards = [],
  onMergeCards,
  guard,
  locale,
  onLocaleChange,
  activeLocale,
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
  marketplaceStatus = null,
  marketplacePublication = null,
  marketplaceReadiness = null,
  onCheckMarketplaceReadiness,
  onPublishToMarketplace,
  onRefreshMarketplacePublication,
  publishingMarketplace = false,
}: CardDetailSectionProps) {
  const { t } = useTranslation();
  const [uploadProgress, setUploadProgress] = useState<{ current: number; total: number } | null>(
    null,
  );
  const [targetCardId, setTargetCardId] = useState<string | null>(null);
  const [mediaToMove, setMediaToMove] = useState<string | null>(null);
  const [versionsOpen, setVersionsOpen] = useState(false);
  const [versions, setVersions] = useState<CardVersion[]>([]);
  const [loadingVersions, setLoadingVersions] = useState(false);
  const [fxData, setFxData] = useState<FxRatesResponse | null>(null);
  const [fxLoading, setFxLoading] = useState(false);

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
    try {
      const targetBase = (baseCurrency || cardPriceCurrency || 'RUB').toUpperCase();
      if (cardDetail.processing_job_id) {
        await refreshJobFxSnapshot(cardDetail.processing_job_id).catch(() => undefined);
      }
      const fresh = await fetchFxRates(targetBase);
      setFxData(fresh);
    } catch {
      // Игнорируем ошибку сети, оставляя текущие курсы
    } finally {
      setFxLoading(false);
    }
  };

  useEffect(() => {
    setVersions([]);
    if (!versionsOpen) {
      return;
    }
    let cancelled = false;
    setLoadingVersions(true);
    void fetchCardVersions(cardDetail.card_id)
      .then((rows) => {
        if (!cancelled) {
          setVersions(rows);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setVersions([]);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingVersions(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [cardDetail.card_id, cardDetail.version, versionsOpen]);
  const reviewItemsPagination = useListPagination(
    cardDetail.review_items,
    REVIEW_ITEMS_PER_PAGE,
    cardDetail.card_id,
  );
  const clarificationsPagination = useListPagination(
    cardDetail.clarifications,
    CLARIFICATIONS_PER_PAGE,
    cardDetail.card_id,
  );

  const runReview = (decision: 'APPROVED' | 'REJECTED') => {
    void (async () => {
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
    })();
  };

  const handleSaveEdit = async (patch: CardEditPatch): Promise<boolean> => {
    if (Object.keys(patch).length === 0) {
      return true;
    }
    const result = await onCardAction(async () => {
      await editCard(cardDetail.card_id, {
        expected_version: guard.version,
        expected_fingerprint: guard.fingerprint,
        ...patch,
      });
    }, t('cardSaved'));
    return result !== false;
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

  const failedChecks = cardDetail.readiness.checks.filter((check) => !check.ok);
  const passedChecks = cardDetail.readiness.checks.filter((check) => check.ok);
  const showMarketSection = Boolean(
    onCheckMarketplaceReadiness ||
    onPublishToMarketplace ||
    marketplacePublication ||
    marketplaceReadiness,
  );
  const marketPubMeta = marketplacePublication
    ? getPublicationStatusMeta(marketplacePublication.status, t)
    : null;
  const isApproved = cardDetail.approval_status === 'APPROVED';
  const marketDisconnected = marketplaceStatus?.connected === false;

  return (
    <div className="mp-surface" style={{ padding: '24px' }}>
      <Stack gap="lg">
        <ProductCardPreview
          cardDetail={cardDetail}
          locale={locale}
          onLocaleChange={onLocaleChange}
          activeLocale={activeLocale}
          busy={busy}
          uploadProgress={uploadProgress}
          onReview={runReview}
          onPreviousCard={onPreviousCard}
          onNextCard={onNextCard}
          onSaveEdit={handleSaveEdit}
          fxRates={fxData?.rates ?? null}
          fxBase={fxData?.base ?? null}
          fxLoading={fxLoading}
          onRefreshFx={(base) => {
            void handleRefreshFx(base);
          }}
          onUploadPhotos={handleUploadPhotos}
          onSetPrimaryPhoto={handleSetPrimaryPhoto}
          onDeletePhoto={handleDeletePhoto}
        />

        <Group gap="xs" wrap="wrap">
          <Button
            size="xs"
            variant="light"
            disabled={busy}
            loading={busy}
            onClick={() =>
              void onCardAction(async () => {
                await regenerateCard(cardDetail.card_id, {
                  expected_version: guard.version,
                  expected_fingerprint: guard.fingerprint,
                  fields: ['title', 'description'],
                  locale,
                });
              }, t('cardRegenerated'))
            }
          >
            {t('regenerateCard')}
          </Button>
          <Button
            size="xs"
            variant="subtle"
            color="gray"
            onClick={() => setVersionsOpen((prev) => !prev)}
          >
            {versionsOpen ? t('cardVersionsHide') : t('cardVersionsShow')}
          </Button>
        </Group>

        <Collapse in={versionsOpen}>
          <Stack gap="xs" className="mp-surface-subtle" p="sm">
            <Text fw={600} size="sm">
              {t('cardVersionsHeading')}
            </Text>
            {loadingVersions ? (
              <Text size="xs" c="dimmed">
                …
              </Text>
            ) : versions.length === 0 ? (
              <Text size="xs" c="dimmed">
                {t('cardVersionsEmpty')}
              </Text>
            ) : (
              versions.map((ver) => (
                <Group
                  key={`${ver.from_version ?? 'init'}-${ver.to_version}-${ver.to_fingerprint}`}
                  justify="space-between"
                  gap="xs"
                  wrap="wrap"
                >
                  <Group gap="xs">
                    <Badge size="xs" variant="light" color="gray">
                      {ver.from_version !== null ? `v${ver.from_version} → ` : ''}v{ver.to_version}
                    </Badge>
                    <Text size="xs">{ver.change_source}</Text>
                  </Group>
                  <Text size="xs" c="dimmed" ff="monospace">
                    {ver.to_fingerprint.slice(0, 8)}
                  </Text>
                </Group>
              ))
            )}
          </Stack>
        </Collapse>

        {otherCards.length > 0 && (
          <Stack gap="xs">
            <Text fw={600} size="sm">
              {t('mediaOrganizeHeading')}
            </Text>
            <Select
              label={t('mediaTargetCard')}
              value={targetCardId}
              onChange={setTargetCardId}
              data={otherCards.map((card) => ({
                value: card.card_id,
                label: card.title || card.card_id,
              }))}
            />
            {cardDetail.media.length > 0 && (
              <Select
                label={t('mediaToMove')}
                value={mediaToMove}
                onChange={setMediaToMove}
                data={cardDetail.media.map((media, index) => ({
                  value: media.id,
                  label: `${t('mediaHeading')} #${index + 1}`,
                }))}
              />
            )}
            <Group gap="xs">
              <Button
                size="xs"
                variant="default"
                disabled={busy || !targetCardId || !mediaToMove}
                onClick={() =>
                  void onCardAction(() =>
                    moveCardMedia(cardDetail.card_id, mediaToMove!, targetCardId!),
                  )
                }
              >
                {t('mediaMove')}
              </Button>
              {onMergeCards && (
                <Button
                  size="xs"
                  variant="default"
                  disabled={busy || !targetCardId}
                  onClick={() => void onMergeCards(targetCardId!)}
                >
                  {t('cardsMerge')}
                </Button>
              )}
            </Group>
          </Stack>
        )}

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
            <Group key={check.code} gap="xs" wrap="nowrap">
              <Text size="xs" c="red" fw={700}>
                !
              </Text>
              <Text size="sm" c="red">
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
          <Stack gap="xs" className="mp-surface-subtle" p="sm">
            <Group justify="space-between" align="center" wrap="wrap" gap="xs">
              <Text fw={600} size="sm">
                {t('marketTitle')}
              </Text>
              <Group gap="xs">
                {marketplaceStatus ? (
                  <Badge
                    color={marketplaceStatus.connected ? 'teal' : 'gray'}
                    variant="light"
                    size="xs"
                  >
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
                  disabled={busy || publishingMarketplace}
                  loading={publishingMarketplace}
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
                      disabled={!isApproved || busy || publishingMarketplace || marketDisconnected}
                      loading={publishingMarketplace}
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
                  disabled={busy || publishingMarketplace}
                  onClick={onRefreshMarketplacePublication}
                >
                  {t('marketRefreshStatus')}
                </Button>
              ) : null}
            </Group>

            {marketplaceReadiness ? (
              <Alert
                color={marketplaceReadiness.ready ? 'teal' : 'yellow'}
                variant="light"
                title={
                  marketplaceReadiness.ready
                    ? t('marketReadinessReady')
                    : t('marketReadinessBlocked')
                }
              >
                {marketplaceReadiness.issues.length > 0 ? (
                  <Stack gap={4}>
                    {marketplaceReadiness.issues.map((issue, idx) => (
                      <Text key={`${issue.code}-${idx}`} size="xs">
                        [{issue.code}] {issue.message}
                      </Text>
                    ))}
                  </Stack>
                ) : null}
              </Alert>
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
                {marketplacePublication.issues.length > 0 ? (
                  <Stack gap={2}>
                    {marketplacePublication.issues.map((issue, idx) => (
                      <Text key={`${issue.code}-${idx}`} size="xs" c="red">
                        [{issue.code}] {issue.message}
                      </Text>
                    ))}
                  </Stack>
                ) : null}
              </Stack>
            ) : null}
          </Stack>
        ) : null}

        {/* Предложения по улучшению — показываем только когда есть кандидаты */}
        {cardDetail.review_items.length > 0 ? (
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
                    await acceptSuitableCandidates(cardDetail.card_id, guard);
                  })
                }
              >
                {t('acceptSuitable')}
              </Button>
            </Group>
            {reviewItemsPagination.pageItems.map((item) => (
              <Group
                key={item.id}
                justify="space-between"
                className="mp-surface-subtle"
                p="xs"
                wrap="wrap"
                gap="xs"
              >
                <Text size="sm" style={{ flex: 1, minWidth: 160 }}>
                  {item.target_field}: {item.candidate_value ?? '—'}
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
                        await decideFieldReview(cardDetail.card_id, item.id, {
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
                        await decideFieldReview(cardDetail.card_id, item.id, {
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
              page={reviewItemsPagination.page}
              totalPages={reviewItemsPagination.totalPages}
              pageSize={reviewItemsPagination.pageSize}
              totalItems={reviewItemsPagination.totalItems}
              onChange={reviewItemsPagination.setPage}
              onPageSizeChange={reviewItemsPagination.setPageSize}
              ariaLabel={t('enrichmentHeading')}
            />
          </Stack>
        ) : null}

        {/* Вопросы и правки */}
        <Stack gap="xs">
          <Text fw={600} size="sm">
            {t('clarificationHeading')}
          </Text>
          {clarificationsPagination.pageItems.map((item) => {
            const answer = clarificationAnswers[item.question_id] ?? '';
            const options = item.answer_options.filter(
              (option): option is { label: string; action?: string; product_id?: string } =>
                typeof option === 'object' && option !== null && 'label' in option,
            );
            return (
              <Stack key={item.id} gap={6} className="mp-surface-subtle" p="sm">
                <Text size="sm">{item.question_text}</Text>
                {item.scope_type === 'media' && (
                  <Image
                    src={`/api/v1/cards/clarifications/${encodeURIComponent(item.question_id)}/preview`}
                    alt={item.question_text}
                    w={120}
                    h={120}
                    fit="contain"
                  />
                )}
                {item.target_field === 'product_merge' && (
                  <Group gap="xs">
                    {(['left', 'right'] as const).map((side) => (
                      <Image
                        key={side}
                        src={`/api/v1/cards/clarifications/${encodeURIComponent(item.question_id)}/preview?side=${side}`}
                        alt={side === 'left' ? 'Первый товар' : 'Второй товар'}
                        w={120}
                        h={120}
                        fit="contain"
                        onError={(event) => {
                          event.currentTarget.style.display = 'none';
                        }}
                      />
                    ))}
                  </Group>
                )}
                {options.length > 0 && (
                  <Group gap="xs">
                    {options.map((option) => {
                      const value = option.action ?? option.product_id ?? '';
                      return (
                        <Button
                          key={value}
                          size="xs"
                          variant="light"
                          disabled={busy || !value || item.status === 'RESOLVED'}
                          onClick={() =>
                            void onCardAction(async () => {
                              await answerClarification(item.question_id, {
                                answer_text: value,
                                question_version: item.question_version,
                              });
                              onClarificationAnswerClear(item.question_id);
                            })
                          }
                        >
                          {option.label}
                        </Button>
                      );
                    })}
                  </Group>
                )}
                {options.length === 0 && (
                  <Group align="flex-end">
                    <TextInput
                      style={{ flex: 1 }}
                      value={answer}
                      onChange={(event) =>
                        onClarificationAnswerChange(item.question_id, event.currentTarget.value)
                      }
                      placeholder={t('clarificationAnswerPlaceholder')}
                    />
                    <Button
                      size="xs"
                      disabled={!answer.trim() || busy}
                      onClick={() =>
                        void onCardAction(async () => {
                          await answerClarification(item.question_id, {
                            answer_text: answer,
                            question_version: item.question_version,
                          });
                          onClarificationAnswerClear(item.question_id);
                        })
                      }
                    >
                      {t('sendAnswer')}
                    </Button>
                  </Group>
                )}
              </Stack>
            );
          })}
          <ListPagination
            page={clarificationsPagination.page}
            totalPages={clarificationsPagination.totalPages}
            pageSize={clarificationsPagination.pageSize}
            totalItems={clarificationsPagination.totalItems}
            onChange={clarificationsPagination.setPage}
            onPageSizeChange={clarificationsPagination.setPageSize}
            ariaLabel={t('clarificationHeading')}
          />
          <Textarea
            label={t('freeRequestLabel')}
            placeholder={t('freeRequestPlaceholder')}
            minRows={2}
            value={requestText}
            onChange={(event) => onRequestTextChange(event.currentTarget.value)}
          />
          <Group>
            <Button
              disabled={!requestText.trim() || busy}
              loading={busy}
              onClick={() =>
                void onCardAction(async () => {
                  await sendUserRequest(cardDetail.card_id, { text: requestText });
                  onRequestTextChange('');
                }, t('requestSent'))
              }
            >
              {t('sendRequest')}
            </Button>
          </Group>
        </Stack>
      </Stack>
    </div>
  );
}
