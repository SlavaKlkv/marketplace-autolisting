import type { LocalizedNotice } from '../../i18n/types';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActionIcon,
  Button,
  Checkbox,
  Collapse,
  Group,
  Stack,
  Text,
  TextInput,
  Textarea,
  UnstyledButton,
} from '@mantine/core';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';

import { answerClarification, sendUserRequest, type CardDetail } from '../../api/client';
import { useListPagination } from '../../hooks/useListPagination';
import { ChevronIcon } from '../ChevronIcon';
import { ListPagination } from '../ListPagination';

const CLARIFICATIONS_PER_PAGE = 5;
// Сколько вариантов ответа показывать сразу; остальные скрыты за «показать ещё»,
// чтобы длинные каталоги не растягивали карточку на телефоне.
const VISIBLE_OPTIONS = 5;

interface ClarificationPreview {
  src: string;
  alt: string;
}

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
    successMessage?: LocalizedNotice,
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
  const [expandedOptions, setExpandedOptions] = useState<Record<string, boolean>>({});
  const [listOpened, setListOpened] = useState(true);
  const [sendingRequest, setSendingRequest] = useState(false);
  const [previewImage, setPreviewImage] = useState<ClarificationPreview | null>(null);
  const previewDialogRef = useRef<HTMLDivElement | null>(null);
  const previewCloseRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    setDismissedIds(new Set());
    setSelectedMediaProducts({});
    setExpandedOptions({});
    setListOpened(true);
    setSendingRequest(false);
    setPreviewImage(null);
  }, [cardId]);

  const closePreview = useCallback(() => {
    setPreviewImage(null);
  }, []);

  useEffect(() => {
    if (!previewImage) {
      return;
    }
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    previewCloseRef.current?.focus();

    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopImmediatePropagation();
        closePreview();
      } else if (event.key === 'Tab') {
        const focusable = previewDialogRef.current?.querySelectorAll<HTMLElement>(
          'button:not(:disabled), [href], [tabindex]:not([tabindex="-1"])',
        );
        if (!focusable?.length) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener('keydown', onKeyDown, true);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener('keydown', onKeyDown, true);
    };
  }, [previewImage, closePreview]);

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

  const hasClarifications = visibleClarifications.length > 0;
  const listRegionId = `mp-clarifications-${cardId}`;

  return (
    <Stack gap="xs">
      {hasClarifications ? (
        <UnstyledButton
          type="button"
          onClick={() => setListOpened((prev) => !prev)}
          aria-expanded={listOpened}
          aria-controls={listRegionId}
          style={{ width: '100%', display: 'flex', alignItems: 'center' }}
        >
          <Group gap="xs" align="center" wrap="nowrap">
            <ChevronIcon opened={listOpened} />
            <Text fw={600} size="sm">
              {t('clarificationHeading')}
            </Text>
            <Text size="sm" c="dimmed">
              {visibleClarifications.length}
            </Text>
          </Group>
        </UnstyledButton>
      ) : (
        <Text fw={600} size="sm">
          {t('clarificationHeading')}
        </Text>
      )}
      <Collapse in={hasClarifications && listOpened} id={listRegionId}>
        <Stack gap="xs">
          {pagination.pageItems.map((item) => {
            const answer = clarificationAnswers[item.question_id] ?? '';
            const mediaPreviewSrc = `/api/v1/cards/clarifications/${encodeURIComponent(item.question_id)}/preview`;
            const options = item.answer_options.filter(
              (option): option is { label: string; action?: string; product_id?: string } =>
                typeof option === 'object' && option !== null && 'label' in option,
            );
            return (
              <Stack key={item.id} gap={6} className="mp-surface-subtle" p="sm">
                <Text size="sm">{item.question_text}</Text>
                {item.scope_type === 'media' && (
                  <button
                    type="button"
                    className="mp-clarification-image-trigger"
                    aria-label={t('clarificationOpenImage', { alt: item.question_text })}
                    onClick={() =>
                      setPreviewImage({ src: mediaPreviewSrc, alt: item.question_text })
                    }
                  >
                    <img src={mediaPreviewSrc} alt={item.question_text} width={120} height={120} />
                  </button>
                )}
                {item.target_field === 'product_merge' && (
                  <Group gap="xs">
                    {(['left', 'right'] as const).map((side) => {
                      const alt = t(
                        side === 'left'
                          ? 'clarificationFirstProduct'
                          : 'clarificationSecondProduct',
                      );
                      const src = `${mediaPreviewSrc}?side=${side}`;
                      return (
                        <button
                          key={side}
                          type="button"
                          className="mp-clarification-image-trigger"
                          aria-label={t('clarificationOpenImage', { alt })}
                          onClick={() => setPreviewImage({ src, alt })}
                        >
                          <img
                            src={src}
                            alt={alt}
                            width={120}
                            height={120}
                            onError={(event) => {
                              event.currentTarget.parentElement!.style.display = 'none';
                            }}
                          />
                        </button>
                      );
                    })}
                  </Group>
                )}
                {options.length > 0 && (
                  <Stack gap="xs">
                    <Group gap="xs" className="mp-clarification-options">
                      {(expandedOptions[item.question_id]
                        ? options
                        : options.slice(0, VISIBLE_OPTIONS)
                      ).map((option) => {
                        const value = option.action ?? option.product_id ?? '';
                        const isMultiMediaOption =
                          item.scope_type === 'media' && Boolean(option.product_id);
                        const checked =
                          isMultiMediaOption &&
                          (selectedMediaProducts[item.question_id] ?? []).includes(
                            option.product_id ?? '',
                          );
                        return (
                          <Group key={value} gap={4} wrap="nowrap" style={{ maxWidth: '100%' }}>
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
                                    ? 'clarificationMerged'
                                    : option.action === 'keep_separate'
                                      ? 'clarificationKeptSeparate'
                                      : 'clarificationAnswerSent';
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
                    {options.length > VISIBLE_OPTIONS && (
                      <Button
                        size="xs"
                        variant="subtle"
                        color="gray"
                        aria-expanded={Boolean(expandedOptions[item.question_id])}
                        onClick={() =>
                          setExpandedOptions((prev) => ({
                            ...prev,
                            [item.question_id]: !prev[item.question_id],
                          }))
                        }
                      >
                        {expandedOptions[item.question_id]
                          ? t('clarificationOptionsShowLess')
                          : t('clarificationOptionsShowMore', {
                              count: options.length - VISIBLE_OPTIONS,
                            })}
                      </Button>
                    )}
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
                              }, 'clarificationAnswerSent');
                            }}
                          >
                            {t('clarificationAttachSelected', {
                              count: (selectedMediaProducts[item.question_id] ?? []).length,
                            })}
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
                        }, 'clarificationAnswerSent')
                      }
                    >
                      {t('sendAnswer')}
                    </Button>
                  </Group>
                )}
              </Stack>
            );
          })}
        </Stack>
      </Collapse>
      {previewImage
        ? createPortal(
            <div
              ref={previewDialogRef}
              className="mp-photo-lightbox-root"
              role="dialog"
              aria-modal="true"
              aria-label={t('clarificationImageAria')}
              onClick={(event) => {
                if (event.target === event.currentTarget) closePreview();
              }}
            >
              <div className="mp-photo-lightbox mp-clarification-lightbox">
                <ActionIcon
                  ref={previewCloseRef}
                  className="mp-photo-lightbox-close"
                  variant="subtle"
                  color="gray"
                  size="lg"
                  aria-label={t('clarificationImageClose')}
                  onClick={closePreview}
                >
                  ✕
                </ActionIcon>
                <div className="mp-photo-lightbox-stage mp-clarification-lightbox-stage">
                  <img
                    className="mp-photo-lightbox-image mp-clarification-lightbox-image"
                    src={previewImage.src}
                    alt={previewImage.alt}
                    draggable={false}
                  />
                </div>
              </div>
            </div>,
            document.body,
          )
        : null}
      {visibleClarifications.length > 0 && listOpened && (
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
              }, 'requestSent'),
            ).finally(() => setSendingRequest(false));
          }}
        >
          {t('sendRequest')}
        </Button>
      </Group>
    </Stack>
  );
}
