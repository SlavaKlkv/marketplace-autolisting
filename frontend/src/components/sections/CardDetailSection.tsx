import {
  Badge,
  Button,
  Divider,
  Group,
  SegmentedControl,
  Stack,
  Text,
  TextInput,
  Textarea,
  Title,
} from '@mantine/core';
import { useTranslation } from 'react-i18next';

import {
  acceptSuitableCandidates,
  answerClarification,
  reviewCard,
  sendUserRequest,
  type CardDetail,
  type CardLocale,
  type CardLocaleCode,
  type VersionGuard,
} from '../../api/client';
import { getApprovalStatusMeta } from '../../utils/statusLabels';

function readFactMap(payload: Record<string, unknown>): Record<string, string> {
  const facts = payload.facts;
  if (!facts || typeof facts !== 'object' || Array.isArray(facts)) {
    return {};
  }
  const result: Record<string, string> = {};
  for (const [key, value] of Object.entries(facts as Record<string, unknown>)) {
    if (value === null || value === undefined) {
      continue;
    }
    const text = String(value).trim();
    if (text) {
      result[key] = text;
    }
  }
  return result;
}

/** Не показываем description, если он просто повторяет title (типичный артефакт fallback). */
function distinctDescription(
  title: string | null | undefined,
  description: string | null | undefined,
): string | null {
  const titleText = (title ?? '').trim();
  const descriptionText = (description ?? '').trim();
  if (!descriptionText) {
    return null;
  }
  if (titleText && descriptionText.toLocaleLowerCase() === titleText.toLocaleLowerCase()) {
    return null;
  }
  return descriptionText;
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
}: CardDetailSectionProps) {
  const { t } = useTranslation();
  const approvalMeta = getApprovalStatusMeta(cardDetail.approval_status, t);
  const facts = readFactMap(cardDetail.payload);
  const displayTitle = activeLocale?.title ?? cardDetail.title ?? t('cardUntitled');
  const originalTitle = activeLocale?.original_title ?? facts.title ?? null;
  const originalDescription = distinctDescription(
    originalTitle,
    activeLocale?.original_description ?? facts.description,
  );
  const localizedTitle = activeLocale?.title ?? cardDetail.title ?? null;
  const localizedDescription = distinctDescription(
    localizedTitle,
    activeLocale?.description ?? facts.description,
  );
  const factRows = (
    [
      ['sku', facts.sku ?? facts.source_product_code],
      ['brand', facts.brand],
      [
        'price',
        cardDetail.price ? `${cardDetail.price.amount} ${cardDetail.price.currency}` : facts.price,
      ],
      ['category', cardDetail.category_path ?? facts.category],
    ] as const
  ).filter(([, value]) => Boolean(value)) as [string, string][];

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

  return (
    <div className="mp-surface" style={{ padding: '24px' }}>
      <Stack gap="lg">
        <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
          <Stack gap={4}>
            <Group gap="sm" align="center" wrap="wrap">
              <Title order={3} size="h4">
                {displayTitle}
              </Title>
              <Badge color={approvalMeta.color} variant="light" size="sm">
                {approvalMeta.label}
              </Badge>
              <Badge color="gray" variant="light" size="sm">
                {t('marketplaceTargetLabel')}: {t('marketplaceTargetEbay')}
              </Badge>
            </Group>
            <Text size="xs" c="dimmed">
              {t('sideBySideHeading')}
              {cardDetail.category_path ? ` · ${cardDetail.category_path}` : ''}
            </Text>
          </Stack>

          <SegmentedControl
            aria-label={t('cardLocaleLabel')}
            size="xs"
            value={locale}
            onChange={(value) => onLocaleChange(value as CardLocaleCode)}
            data={[
              { label: 'RU', value: 'ru' },
              { label: 'EN', value: 'en' },
              { label: '中文', value: 'zh-CN' },
            ]}
          />
        </Group>

        <Group align="stretch" grow preventGrowOverflow={false} gap="md">
          <div className="mp-surface-subtle" style={{ padding: '16px', flex: 1, minWidth: 220 }}>
            <Stack gap="xs">
              <Group justify="space-between" align="center">
                <Text size="xs" fw={700} c="dimmed" tt="uppercase">
                  {t('originalColumn')}
                </Text>
                {activeLocale?.is_original ? (
                  <Badge color="gray" variant="light" size="xs">
                    {activeLocale.origin_label || t('originalMarker')}
                  </Badge>
                ) : null}
              </Group>
              <Text size="sm" fw={600}>
                {originalTitle ?? '—'}
              </Text>
              {originalDescription ? (
                <Text size="sm" c="dimmed">
                  {originalDescription}
                </Text>
              ) : null}
            </Stack>
          </div>

          <div className="mp-surface-subtle" style={{ padding: '16px', flex: 1, minWidth: 220 }}>
            <Stack gap="xs">
              <Group justify="space-between" align="center">
                <Text size="xs" fw={700} c="dimmed" tt="uppercase">
                  {t('localizedColumn')}
                </Text>
                <Badge color="gray" variant="outline" size="xs">
                  {t('marketplaceTargetEbay')}
                </Badge>
              </Group>
              <Text size="sm" fw={600}>
                {localizedTitle ?? '—'}
              </Text>
              {localizedDescription ? (
                <Text size="sm" c="dimmed">
                  {localizedDescription}
                </Text>
              ) : null}
            </Stack>
          </div>
        </Group>

        {factRows.length > 0 ? (
          <Stack gap={6}>
            <Text fw={600} size="sm">
              {t('cardFactsHeading')}
            </Text>
            {factRows.map(([key, value]) => (
              <Group
                key={key}
                justify="space-between"
                gap="sm"
                className="mp-surface-subtle"
                p="xs"
              >
                <Text size="sm" c="dimmed">
                  {key}
                </Text>
                <Text size="sm" ta="right">
                  {value}
                </Text>
              </Group>
            ))}
          </Stack>
        ) : null}

        <Group gap="sm">
          <Button loading={busy} onClick={() => runReview('APPROVED')}>
            {t('approveCard')}
          </Button>
          <Button color="red" variant="light" loading={busy} onClick={() => runReview('REJECTED')}>
            {t('rejectCard')}
          </Button>
        </Group>

        <Divider />

        <Stack gap="xs">
          <Group justify="space-between" align="center">
            <Text fw={600} size="sm">
              {t('readinessHeading')}
            </Text>
            <Badge color={cardDetail.readiness.ready ? 'teal' : 'yellow'} variant="light">
              {cardDetail.readiness.ready ? t('readinessReady') : t('readinessBlocked')}
            </Badge>
          </Group>
          {cardDetail.readiness.checks.map((check) => (
            <Group key={check.code} gap="xs" wrap="nowrap">
              <Text size="xs" c={check.ok ? 'teal' : 'red'} fw={700}>
                {check.ok ? '✓' : '!'}
              </Text>
              <Text size="sm" c={check.ok ? 'dimmed' : 'red'}>
                {check.message || check.code}
              </Text>
            </Group>
          ))}
        </Stack>

        <Stack gap="xs">
          <Text fw={600} size="sm">
            {t('enrichmentHeading')}
          </Text>
          {cardDetail.review_items.length === 0 ? (
            <Text size="sm" c="dimmed">
              {t('enrichmentEmpty')}
            </Text>
          ) : (
            cardDetail.review_items.map((item) => (
              <Group key={item.id} justify="space-between" className="mp-surface-subtle" p="xs">
                <Text size="sm">
                  {item.target_field}: {item.candidate_value ?? '—'}
                </Text>
                <Badge variant="light" color="gray" size="xs">
                  {item.source_type ?? item.status}
                </Badge>
              </Group>
            ))
          )}
          {cardDetail.review_items.length > 0 ? (
            <Group>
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
          ) : null}
        </Stack>

        <Stack gap="xs">
          <Text fw={600} size="sm">
            {t('mediaHeading')}
          </Text>
          {cardDetail.media.length === 0 ? (
            <Text size="sm" c="dimmed">
              {t('mediaEmpty')}
            </Text>
          ) : (
            cardDetail.media.map((item) => (
              <Group key={item.id} justify="space-between" className="mp-surface-subtle" p="xs">
                <Text size="sm">{item.storage_key}</Text>
                <Group gap="xs">
                  {item.is_primary ? (
                    <Badge size="xs" variant="light">
                      {t('mediaPrimary')}
                    </Badge>
                  ) : null}
                  {item.is_excluded ? (
                    <Badge size="xs" color="gray" variant="light">
                      {t('mediaExcluded')}
                    </Badge>
                  ) : null}
                </Group>
              </Group>
            ))
          )}
        </Stack>

        <Stack gap="xs">
          <Text fw={600} size="sm">
            {t('clarificationHeading')}
          </Text>
          {cardDetail.clarifications.map((item) => {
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
