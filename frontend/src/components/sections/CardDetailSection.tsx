import { useState } from 'react';
import {
  Alert,
  Anchor,
  Badge,
  Button,
  Divider,
  Group,
  Stack,
  Text,
  TextInput,
  Textarea,
} from '@mantine/core';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';

import {
  acceptSuitableCandidates,
  answerClarification,
  deleteCardMedia,
  editCard,
  reviewCard,
  sendUserRequest,
  uploadCardMedia,
  type CardDetail,
  type CardLocale,
  type CardLocaleCode,
  type CardPublicationSummary,
  type EbayReadinessReport,
  type EbayStatus,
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
  ebayStatus?: EbayStatus | null;
  ebayPublication?: CardPublicationSummary | null;
  ebayReadiness?: EbayReadinessReport | null;
  onCheckEbayReadiness?: () => void;
  onPublishToEbay?: () => void;
  onRefreshEbayPublication?: () => void;
  publishingEbay?: boolean;
}

export function CardDetailSection({
  cardDetail,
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
  ebayStatus = null,
  ebayPublication = null,
  ebayReadiness = null,
  onCheckEbayReadiness,
  onPublishToEbay,
  onRefreshEbayPublication,
  publishingEbay = false,
}: CardDetailSectionProps) {
  const { t } = useTranslation();
  const [uploadProgress, setUploadProgress] = useState<{ current: number; total: number } | null>(
    null,
  );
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
  const showEbaySection = Boolean(
    onCheckEbayReadiness || onPublishToEbay || ebayPublication || ebayReadiness,
  );
  const ebayPubMeta = ebayPublication ? getPublicationStatusMeta(ebayPublication.status, t) : null;
  const isApproved = cardDetail.approval_status === 'APPROVED';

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
          onSaveEdit={handleSaveEdit}
          onUploadPhotos={handleUploadPhotos}
          onSetPrimaryPhoto={handleSetPrimaryPhoto}
          onDeletePhoto={handleDeletePhoto}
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

        {showEbaySection ? (
          <Stack gap="xs" className="mp-surface-subtle" p="sm">
            <Group justify="space-between" align="center" wrap="wrap" gap="xs">
              <Text fw={600} size="sm">
                {t('ebaySandboxTitle')}
              </Text>
              <Group gap="xs">
                {ebayStatus ? (
                  <Badge color={ebayStatus.connected ? 'teal' : 'gray'} variant="light" size="xs">
                    {ebayStatus.connected ? t('ebayConnected') : t('ebayDisconnected')}
                  </Badge>
                ) : null}
                {ebayPubMeta ? (
                  <Badge color={ebayPubMeta.color} variant="light" size="sm">
                    {ebayPubMeta.label}
                  </Badge>
                ) : null}
              </Group>
            </Group>

            {ebayStatus && !ebayStatus.connected ? (
              <Text size="xs" c="dimmed">
                {t('ebayDisconnectedHint')}
              </Text>
            ) : null}

            {!isApproved ? (
              <Text size="xs" c="dimmed">
                {t('ebayPublishRequiresApproval')}
              </Text>
            ) : null}

            <Group gap="xs" wrap="wrap">
              {onCheckEbayReadiness ? (
                <Button
                  size="xs"
                  variant="default"
                  disabled={busy || publishingEbay}
                  loading={publishingEbay}
                  onClick={onCheckEbayReadiness}
                >
                  {t('ebayCheckReadiness')}
                </Button>
              ) : null}
              {onPublishToEbay ? (
                <Button
                  size="xs"
                  color="blue"
                  disabled={!isApproved || busy || publishingEbay}
                  loading={publishingEbay}
                  onClick={onPublishToEbay}
                >
                  {t('ebayPublishCard')}
                </Button>
              ) : null}
              {onRefreshEbayPublication && ebayPublication ? (
                <Button
                  size="xs"
                  variant="subtle"
                  disabled={busy || publishingEbay}
                  onClick={onRefreshEbayPublication}
                >
                  {t('ebayRefreshStatus')}
                </Button>
              ) : null}
            </Group>

            {ebayReadiness ? (
              <Alert
                color={ebayReadiness.ready ? 'teal' : 'yellow'}
                variant="light"
                title={ebayReadiness.ready ? t('ebayReadinessReady') : t('ebayReadinessBlocked')}
              >
                {ebayReadiness.issues.length > 0 ? (
                  <Stack gap={4}>
                    {ebayReadiness.issues.map((issue, idx) => (
                      <Text key={`${issue.code}-${idx}`} size="xs">
                        [{issue.code}] {issue.message}
                      </Text>
                    ))}
                  </Stack>
                ) : null}
              </Alert>
            ) : null}

            {ebayPublication ? (
              <Stack gap={4}>
                {ebayPublication.listing_id ? (
                  <Group gap="xs" wrap="wrap">
                    <Text size="xs" fw={500}>
                      {t('ebayListingIdLabel')}: {ebayPublication.listing_id}
                    </Text>
                    {ebayPublication.listing_url ? (
                      <Anchor
                        href={ebayPublication.listing_url}
                        target="_blank"
                        rel="noreferrer"
                        size="xs"
                      >
                        {t('ebayOpenListing')}
                      </Anchor>
                    ) : null}
                  </Group>
                ) : null}
                {ebayPublication.confirmed_via_readback ? (
                  <Text size="xs" c="teal">
                    ✓ {t('ebayConfirmedReadback')}
                  </Text>
                ) : null}
                {ebayPublication.error_message ? (
                  <Text size="xs" c="red">
                    {ebayPublication.error_message}
                  </Text>
                ) : null}
                {ebayPublication.issues.length > 0 ? (
                  <Stack gap={2}>
                    {ebayPublication.issues.map((issue, idx) => (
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
              <Group key={item.id} justify="space-between" className="mp-surface-subtle" p="xs">
                <Text size="sm">
                  {item.target_field}: {item.candidate_value ?? '—'}
                </Text>
                <Badge variant="light" color="gray" size="xs">
                  {item.source_type ?? item.status}
                </Badge>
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
            return (
              <Stack key={item.id} gap={6} className="mp-surface-subtle" p="sm">
                <Text size="sm">{item.question_text}</Text>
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
