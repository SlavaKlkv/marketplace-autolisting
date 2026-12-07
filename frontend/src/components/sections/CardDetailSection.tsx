import {
  Badge,
  Button,
  Card,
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
  onCardAction: (action: () => Promise<unknown>) => void;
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
}: CardDetailSectionProps) {
  const { t } = useTranslation();

  return (
    <Card withBorder radius="md" padding="lg">
      <Stack gap="md">
        <Group justify="space-between" align="flex-start">
          <div>
            <Title order={3}>{t('sideBySideHeading')}</Title>
            <Text size="sm" c="dimmed">
              {cardDetail.card_id} · v{cardDetail.version} · {cardDetail.approval_status}
            </Text>
          </div>
          <SegmentedControl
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

        <Group align="flex-start" grow preventGrowOverflow={false}>
          <Stack gap="xs" style={{ flex: 1, minWidth: 220 }}>
            <Text fw={600}>{t('originalColumn')}</Text>
            <Text size="sm">{activeLocale?.original_title ?? '—'}</Text>
            <Text size="sm" c="dimmed">
              {activeLocale?.original_description ?? '—'}
            </Text>
            {activeLocale?.is_original ? (
              <Badge color="grape" variant="light">
                {activeLocale.origin_label || t('originalMarker')}
              </Badge>
            ) : null}
          </Stack>
          <Stack gap="xs" style={{ flex: 1, minWidth: 220 }}>
            <Text fw={600}>{t('localizedColumn')}</Text>
            <Text size="sm">{activeLocale?.title ?? cardDetail.title ?? '—'}</Text>
            <Text size="sm" c="dimmed">
              {activeLocale?.description ?? '—'}
            </Text>
            <Group gap="xs">
              {Object.entries(cardDetail.field_origins).map(([field, origin]) => (
                <Badge key={field} variant="outline" color="gray">
                  {field}: {origin}
                </Badge>
              ))}
            </Group>
          </Stack>
        </Group>

        <Group>
          <Button
            loading={busy}
            onClick={() =>
              void onCardAction(async () => {
                await reviewCard(cardDetail.card_id, {
                  ...guard,
                  decision: 'APPROVED',
                });
              })
            }
          >
            {t('approveCard')}
          </Button>
          <Button
            color="red"
            variant="light"
            loading={busy}
            onClick={() =>
              void onCardAction(async () => {
                await reviewCard(cardDetail.card_id, {
                  ...guard,
                  decision: 'REJECTED',
                });
              })
            }
          >
            {t('rejectCard')}
          </Button>
        </Group>

        <Stack gap="xs">
          <Text fw={600}>{t('enrichmentHeading')}</Text>
          {cardDetail.review_items.length === 0 ? (
            <Text size="sm" c="dimmed">
              {t('enrichmentEmpty')}
            </Text>
          ) : (
            cardDetail.review_items.map((item) => (
              <Group key={item.id} justify="space-between">
                <Text size="sm">
                  {item.target_field}: {item.candidate_value ?? '—'}
                </Text>
                <Badge variant="light">{item.source_type ?? item.status}</Badge>
              </Group>
            ))
          )}
          <Button
            variant="light"
            disabled={cardDetail.review_items.length === 0 || busy}
            onClick={() =>
              void onCardAction(async () => {
                await acceptSuitableCandidates(cardDetail.card_id, guard);
              })
            }
          >
            {t('acceptSuitable')}
          </Button>
        </Stack>

        <Stack gap="xs">
          <Text fw={600}>{t('mediaHeading')}</Text>
          {cardDetail.media.length === 0 ? (
            <Text size="sm" c="dimmed">
              {t('mediaEmpty')}
            </Text>
          ) : (
            cardDetail.media.map((item) => (
              <Text key={item.id} size="sm">
                {item.storage_key}
                {item.is_primary ? ` · ${t('mediaPrimary')}` : ''}
                {item.is_excluded ? ` · ${t('mediaExcluded')}` : ''}
              </Text>
            ))
          )}
        </Stack>

        <Stack gap="xs">
          <Text fw={600}>{t('readinessHeading')}</Text>
          <Badge color={cardDetail.readiness.ready ? 'teal' : 'yellow'}>
            {cardDetail.readiness.ready ? t('readinessReady') : t('readinessBlocked')}
          </Badge>
          {cardDetail.readiness.checks.map((check) => (
            <Text key={check.code} size="sm" c={check.ok ? 'dimmed' : 'red'}>
              {check.code}: {check.message}
            </Text>
          ))}
        </Stack>

        <Stack gap="xs">
          <Text fw={600}>{t('clarificationHeading')}</Text>
          {cardDetail.clarifications.map((item) => {
            const answer = clarificationAnswers[item.question_id] ?? '';
            return (
              <Stack key={item.id} gap={4}>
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
            minRows={2}
            value={requestText}
            onChange={(event) => onRequestTextChange(event.currentTarget.value)}
          />
          <Button
            variant="light"
            disabled={!requestText.trim() || busy}
            onClick={() =>
              void onCardAction(async () => {
                await sendUserRequest(cardDetail.card_id, { text: requestText });
                onRequestTextChange('');
              })
            }
          >
            {t('sendRequest')}
          </Button>
        </Stack>
      </Stack>
    </Card>
  );
}
