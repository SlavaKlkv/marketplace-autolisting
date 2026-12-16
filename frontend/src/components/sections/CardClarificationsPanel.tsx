import { useEffect, useMemo, useState } from 'react';
import { Button, Checkbox, Group, Image, Stack, Text, TextInput, Textarea } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import { answerClarification, sendUserRequest, type CardDetail } from '../../api/client';
import { useListPagination } from '../../hooks/useListPagination';
import { ListPagination } from '../ListPagination';

const CLARIFICATIONS_PER_PAGE = 5;

interface CardClarificationsPanelProps {
  cardId: string;
  clarifications: CardDetail['clarifications'];
  clarificationAnswers: Record<string, string>;
  onClarificationAnswerChange: (questionId: string, value: string) => void;
  onClarificationAnswerClear: (questionId: string) => void;
  requestText: string;
  onRequestTextChange: (value: string) => void;
  busy: boolean;
  onCardAction: (
    action: () => Promise<unknown>,
    successMessage?: string,
  ) => Promise<boolean | void> | void;
}

/** Блок уточняющих вопросов и свободного запроса на правку карточки. */
export function CardClarificationsPanel({
  cardId,
  clarifications,
  clarificationAnswers,
  onClarificationAnswerChange,
  onClarificationAnswerClear,
  requestText,
  onRequestTextChange,
  busy,
  onCardAction,
}: CardClarificationsPanelProps) {
  const { t } = useTranslation();
  const [dismissedIds, setDismissedIds] = useState<Set<string>>(() => new Set());
  const [selectedMediaProducts, setSelectedMediaProducts] = useState<Record<string, string[]>>({});
  const [sendingRequest, setSendingRequest] = useState(false);

  useEffect(() => {
    setDismissedIds(new Set());
    setSelectedMediaProducts({});
    setSendingRequest(false);
  }, [cardId]);

  const visibleClarifications = useMemo(
    () =>
      clarifications.filter(
        (item) => item.status === 'OPEN' && !dismissedIds.has(item.question_id),
      ),
    [clarifications, dismissedIds],
  );

  const pagination = useListPagination(visibleClarifications, CLARIFICATIONS_PER_PAGE, cardId);

  const dismissQuestion = (questionId: string) => {
    setDismissedIds((prev) => {
      if (prev.has(questionId)) {
        return prev;
      }
      const next = new Set(prev);
      next.add(questionId);
      return next;
    });
  };

  const toggleMediaProduct = (questionId: string, productId: string) => {
    setSelectedMediaProducts((prev) => {
      const current = prev[questionId] ?? [];
      const next = current.includes(productId)
        ? current.filter((id) => id !== productId)
        : [...current, productId];
      return { ...prev, [questionId]: next };
    });
  };

  return (
    <Stack gap="xs">
      <Text fw={600} size="sm">
        {t('clarificationHeading')}
      </Text>
      {pagination.pageItems.map((item) => {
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
              <Stack gap="xs">
                <Group gap="xs">
                  {options.map((option) => {
                    const value = option.action ?? option.product_id ?? '';
                    const isMultiMediaOption =
                      item.scope_type === 'media' && Boolean(option.product_id);
                    const checked =
                      isMultiMediaOption &&
                      (selectedMediaProducts[item.question_id] ?? []).includes(
                        option.product_id ?? '',
                      );
                    return (
                      <Group key={value} gap={4} wrap="nowrap">
                        {isMultiMediaOption && (
                          <Checkbox
                            size="xs"
                            aria-label={option.label}
                            checked={checked}
                            disabled={busy}
                            onChange={() =>
                              toggleMediaProduct(item.question_id, option.product_id ?? '')
                            }
                          />
                        )}
                        <Button
                          size="xs"
                          variant={option.action === 'skip' ? 'subtle' : 'default'}
                          color={option.action === 'skip' ? 'gray' : undefined}
                          disabled={busy || !value}
                          onClick={() => {
                            const successMessage =
                              option.action === 'merge'
                                ? t('clarificationMerged')
                                : option.action === 'keep_separate'
                                  ? t('clarificationKeptSeparate')
                                  : t('clarificationAnswerSent');
                            void onCardAction(async () => {
                              await answerClarification(item.question_id, {
                                answer_text: value,
                                question_version: item.question_version,
                              });
                              dismissQuestion(item.question_id);
                              onClarificationAnswerClear(item.question_id);
                            }, successMessage);
                          }}
                        >
                          {option.label}
                        </Button>
                      </Group>
                    );
                  })}
                </Group>
                {item.scope_type === 'media' &&
                  (selectedMediaProducts[item.question_id] ?? []).length > 1 && (
                    <Group>
                      <Button
                        size="xs"
                        disabled={busy}
                        onClick={() => {
                          const ids = selectedMediaProducts[item.question_id] ?? [];
                          void onCardAction(async () => {
                            await answerClarification(item.question_id, {
                              answer_text: ids.join(','),
                              question_version: item.question_version,
                            });
                            setSelectedMediaProducts((prev) => ({
                              ...prev,
                              [item.question_id]: [],
                            }));
                            dismissQuestion(item.question_id);
                            onClarificationAnswerClear(item.question_id);
                          }, t('clarificationAnswerSent'));
                        }}
                      >
                        Привязать к выбранным (
                        {(selectedMediaProducts[item.question_id] ?? []).length})
                      </Button>
                    </Group>
                  )}
              </Stack>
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
                      dismissQuestion(item.question_id);
                      onClarificationAnswerClear(item.question_id);
                    }, t('clarificationAnswerSent'))
                  }
                >
                  {t('sendAnswer')}
                </Button>
              </Group>
            )}
          </Stack>
        );
      })}
      {visibleClarifications.length > 0 && (
        <ListPagination
          page={pagination.page}
          totalPages={pagination.totalPages}
          pageSize={pagination.pageSize}
          totalItems={pagination.totalItems}
          onChange={pagination.setPage}
          onPageSizeChange={pagination.setPageSize}
          ariaLabel={t('clarificationHeading')}
        />
      )}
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
          loading={sendingRequest}
          onClick={() => {
            setSendingRequest(true);
            void Promise.resolve(
              onCardAction(async () => {
                await sendUserRequest(cardId, { text: requestText });
                onRequestTextChange('');
              }, t('requestSent')),
            ).finally(() => setSendingRequest(false));
          }}
        >
          {t('sendRequest')}
        </Button>
      </Group>
    </Stack>
  );
}
