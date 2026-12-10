import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Badge,
  Button,
  Group,
  ActionIcon,
  NativeSelect,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  Textarea,
} from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { CardDetail, CardLocale, CardLocaleCode } from '../../api/client';
import { getApprovalStatusMeta } from '../../utils/statusLabels';
import { CardPhotoGallery } from './CardPhotoGallery';
import {
  CURRENCY_OPTIONS,
  areDraftsEqual,
  buildCardEditPatch,
  buildInitialDraft,
  distinctDescription,
  formatAttributeLabel,
  isValidPriceAmount,
  readStringRecord,
  type CardDraft,
  type CardEditPatch,
} from './productCardDraft';

export type { CardEditPatch };

interface ProductCardPreviewProps {
  cardDetail: CardDetail;
  locale: CardLocaleCode;
  onLocaleChange: (locale: CardLocaleCode) => void;
  activeLocale: CardLocale | undefined;
  busy: boolean;
  uploadProgress: { current: number; total: number } | null;
  onReview: (decision: 'APPROVED' | 'REJECTED') => void;
  onPreviousCard?: () => void;
  onNextCard?: () => void;
  onSaveEdit: (patch: CardEditPatch) => Promise<boolean>;
  onUploadPhotos: (files: File[]) => void;
  onSetPrimaryPhoto: (mediaId: string) => void;
  onDeletePhoto: (mediaId: string) => void;
}

/** Редактируемая карточка товара для проверки, загрузки фотографий и модерации. */
export function ProductCardPreview({
  cardDetail,
  locale,
  onLocaleChange,
  activeLocale,
  busy,
  uploadProgress,
  onReview,
  onPreviousCard,
  onNextCard,
  onSaveEdit,
  onUploadPhotos,
  onSetPrimaryPhoto,
  onDeletePhoto,
}: ProductCardPreviewProps) {
  const { t } = useTranslation();
  const approvalMeta = getApprovalStatusMeta(cardDetail.approval_status, t);
  const facts = useMemo(
    () => readStringRecord(cardDetail.payload.facts),
    [cardDetail.payload.facts],
  );

  const marketplace =
    typeof cardDetail.payload.marketplace === 'string' ? cardDetail.payload.marketplace.trim() : '';

  const originalTitle = activeLocale?.original_title ?? facts.title ?? null;
  const originalDescription = distinctDescription(
    originalTitle,
    activeLocale?.original_description ?? facts.description,
  );

  const initialDraft = useMemo(
    () => buildInitialDraft(cardDetail, locale, activeLocale),
    [cardDetail, locale, activeLocale],
  );

  const [draft, setDraft] = useState<CardDraft>(initialDraft);
  const [priceError, setPriceError] = useState<string | null>(null);

  useEffect(() => {
    setDraft(initialDraft);
    setPriceError(null);
  }, [initialDraft]);

  const isDirty = !areDraftsEqual(draft, initialDraft);
  const touchStart = useRef<{ x: number; y: number } | null>(null);

  const handleTouchEnd = (event: React.TouchEvent) => {
    const start = touchStart.current;
    touchStart.current = null;
    if (!start || busy || isDirty || event.changedTouches.length !== 1) return;
    const deltaX = event.changedTouches[0].clientX - start.x;
    const deltaY = event.changedTouches[0].clientY - start.y;
    if (Math.abs(deltaX) < 70 || Math.abs(deltaX) < Math.abs(deltaY) * 1.5) return;
    if (deltaX > 0) onPreviousCard?.();
    else onNextCard?.();
  };

  const currencyChoices = useMemo(() => {
    const unique = new Set(CURRENCY_OPTIONS);
    if (draft.priceCurrency) {
      unique.add(draft.priceCurrency);
    }
    return Array.from(unique);
  }, [draft.priceCurrency]);

  const extraAttributeKeys = Object.keys(draft.extraAttributes);

  const handleReset = () => {
    setDraft(initialDraft);
    setPriceError(null);
  };

  const handleSave = () => {
    if (!isValidPriceAmount(draft.priceAmount)) {
      setPriceError(t('priceInvalidError'));
      return;
    }
    setPriceError(null);
    const patch = buildCardEditPatch(cardDetail, locale, draft, initialDraft);
    void onSaveEdit(patch);
  };

  return (
    <Stack
      gap="lg"
      onTouchStart={(event) => {
        if (event.touches.length === 1) {
          touchStart.current = { x: event.touches[0].clientX, y: event.touches[0].clientY };
        }
      }}
      onTouchEnd={handleTouchEnd}
      onTouchCancel={() => {
        touchStart.current = null;
      }}
    >
      {/* Верхняя строка: категория, статусы, переключатель языка */}
      <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
        <Stack gap={6} style={{ minWidth: 0, flex: '1 1 240px' }}>
          <Group gap="xs" align="center" wrap="wrap">
            <Text size="xs" fw={600} c="dimmed" tt="uppercase">
              {t('sideBySideHeading')}
            </Text>
            <Badge color={approvalMeta.color} variant="light" size="sm">
              {approvalMeta.label}
            </Badge>
            {marketplace ? (
              <Badge color="gray" variant="light" size="sm">
                {t('marketplaceTargetLabel')}: {marketplace}
              </Badge>
            ) : null}
          </Group>
          <Text size="xs" c="dimmed">
            {draft.category.trim() || t('categoryNotSet')}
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

      {/* Основная витринная сетка: интерактивная фото-зона слева + редактируемые поля справа */}
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: '20px',
          alignItems: 'flex-start',
        }}
      >
        <CardPhotoGallery
          cardId={cardDetail.card_id}
          media={cardDetail.media}
          busy={busy}
          uploadProgress={uploadProgress}
          onUploadFiles={onUploadPhotos}
          onSetPrimary={onSetPrimaryPhoto}
          onDeleteMedia={onDeletePhoto}
        />

        <Stack gap="sm" style={{ flex: '1 1 260px', minWidth: 0 }}>
          <TextInput
            label={t('factLabelTitle')}
            placeholder={t('titlePlaceholder')}
            value={draft.title}
            disabled={busy}
            onChange={(event) => {
              const value = event.currentTarget.value;
              setDraft((current) => ({ ...current, title: value }));
            }}
          />

          <Group gap="xs" align="flex-start" wrap="nowrap">
            <TextInput
              style={{ flex: 1, minWidth: 0 }}
              label={t('priceAmountLabel')}
              placeholder={t('priceAmountPlaceholder')}
              inputMode="decimal"
              value={draft.priceAmount}
              error={priceError}
              disabled={busy}
              onChange={(event) => {
                const value = event.currentTarget.value;
                setPriceError(null);
                setDraft((current) => ({ ...current, priceAmount: value }));
              }}
            />
            <NativeSelect
              w={96}
              label={t('priceCurrencyLabel')}
              data={currencyChoices}
              value={draft.priceCurrency}
              disabled={busy}
              onChange={(event) => {
                const value = event.currentTarget.value;
                setDraft((current) => ({ ...current, priceCurrency: value }));
              }}
            />
          </Group>

          <Textarea
            label={t('descriptionHeading')}
            placeholder={t('descriptionPlaceholder')}
            autosize
            minRows={3}
            maxRows={10}
            value={draft.description}
            disabled={busy}
            onChange={(event) => {
              const value = event.currentTarget.value;
              setDraft((current) => ({ ...current, description: value }));
            }}
          />

          {isDirty ? (
            <Stack gap={6} mt={4}>
              <Group gap="xs" wrap="wrap">
                <Button loading={busy} onClick={handleSave}>
                  {t('saveChanges')}
                </Button>
                <Button variant="default" disabled={busy} onClick={handleReset}>
                  {t('resetChanges')}
                </Button>
              </Group>
              <Text size="xs" c="dimmed">
                {t('unsavedChangesHint')}
              </Text>
            </Stack>
          ) : null}

          <Group gap="xs" mt="xs" wrap="nowrap" justify="space-between">
            <ActionIcon
              variant="subtle"
              color="gray"
              size="lg"
              aria-label={t('previousCard')}
              disabled={busy || isDirty || !onPreviousCard}
              onClick={onPreviousCard}
            >
              <span aria-hidden="true" style={{ fontSize: 28, lineHeight: 1 }}>
                ‹
              </span>
            </ActionIcon>
            <Group gap="xs" wrap="nowrap" justify="center">
              <Button
                size="sm"
                loading={busy}
                disabled={busy || isDirty}
                variant={isDirty ? 'default' : 'filled'}
                onClick={() => onReview('APPROVED')}
              >
                {t('approveCard')}
              </Button>
              <Button
                size="sm"
                color="red"
                variant="light"
                loading={busy}
                disabled={busy}
                onClick={() => onReview('REJECTED')}
              >
                {t('rejectCard')}
              </Button>
            </Group>
            <ActionIcon
              variant="subtle"
              color="gray"
              size="lg"
              aria-label={t('nextCard')}
              disabled={busy || isDirty || !onNextCard}
              onClick={onNextCard}
            >
              <span aria-hidden="true" style={{ fontSize: 28, lineHeight: 1 }}>
                ›
              </span>
            </ActionIcon>
          </Group>
        </Stack>
      </div>

      {/* Редактируемые характеристики */}
      <Stack gap="xs">
        <Text fw={600} size="sm">
          {t('specsHeading')}
        </Text>
        <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
          <TextInput
            label={t('factLabelCategory')}
            placeholder={t('categoryPlaceholder')}
            value={draft.category}
            disabled={busy}
            onChange={(event) => {
              const value = event.currentTarget.value;
              setDraft((current) => ({ ...current, category: value }));
            }}
          />
          <TextInput
            label={t('factLabelBrand')}
            placeholder={t('fieldPlaceholderEmpty')}
            value={draft.brand}
            disabled={busy}
            onChange={(event) => {
              const value = event.currentTarget.value;
              setDraft((current) => ({ ...current, brand: value }));
            }}
          />
          <TextInput
            label={t('factLabelSku')}
            placeholder={t('fieldPlaceholderEmpty')}
            value={draft.sku}
            disabled={busy}
            onChange={(event) => {
              const value = event.currentTarget.value;
              setDraft((current) => ({ ...current, sku: value }));
            }}
          />
          {extraAttributeKeys.map((key) => (
            <TextInput
              key={key}
              label={formatAttributeLabel(key, t)}
              placeholder={t('fieldPlaceholderEmpty')}
              value={draft.extraAttributes[key]}
              disabled={busy}
              onChange={(event) => {
                const value = event.currentTarget.value;
                setDraft((current) => ({
                  ...current,
                  extraAttributes: { ...current.extraAttributes, [key]: value },
                }));
              }}
            />
          ))}
        </SimpleGrid>
      </Stack>

      {/* Оригинал из каталога для быстрой сверки */}
      {originalTitle || originalDescription ? (
        <div className="mp-surface-subtle" style={{ padding: '12px 14px' }}>
          <Stack gap={4}>
            <Group justify="space-between" align="center">
              <Text size="xs" fw={700} c="dimmed" tt="uppercase">
                {t('originalColumn')}
              </Text>
              {activeLocale?.is_original || activeLocale?.origin_label ? (
                <Badge color="gray" variant="light" size="xs">
                  {activeLocale.origin_label || t('originalMarker')}
                </Badge>
              ) : (
                <Badge color="gray" variant="light" size="xs">
                  {t('originalSourceHeading')}
                </Badge>
              )}
            </Group>
            <Text size="sm" fw={600}>
              {originalTitle ?? '—'}
            </Text>
            {originalDescription ? (
              <Text size="xs" c="dimmed">
                {originalDescription}
              </Text>
            ) : null}
          </Stack>
        </div>
      ) : null}
    </Stack>
  );
}
