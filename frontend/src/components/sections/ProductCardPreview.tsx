import { useEffect, useMemo, useState } from 'react';
import {
  Badge,
  Button,
  Group,
  NativeSelect,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  Textarea,
} from '@mantine/core';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';

import type { CardDetail, CardLocale, CardLocaleCode } from '../../api/client';
import { getApprovalStatusMeta } from '../../utils/statusLabels';
import { CardPhotoGallery } from './CardPhotoGallery';

const CURRENCY_OPTIONS = ['RUB', 'USD', 'CNY', 'EUR', 'GBP', 'KZT', 'BYN', 'UAH', 'TRY', 'AED'];
const KNOWN_EXTRA_ATTRIBUTE_KEYS = [
  'model_code',
  'color',
  'material',
  'dimensions',
  'weight',
  'warranty',
] as const;

const ATTRIBUTE_LABEL_KEYS: Record<string, string> = {
  model_code: 'factLabelModel',
  color: 'factLabelColor',
  material: 'factLabelMaterial',
  dimensions: 'factLabelDimensions',
  weight: 'factLabelWeight',
  warranty: 'factLabelWarranty',
};

export interface CardEditPatch {
  fields?: Record<string, unknown>;
  locale_edits?: Partial<Record<CardLocaleCode, { title?: string; description?: string }>>;
  price?: { amount: string; currency: string };
  clear_price?: boolean;
  category?: { code: string; path: string };
}

interface CardDraft {
  title: string;
  description: string;
  priceAmount: string;
  priceCurrency: string;
  category: string;
  brand: string;
  sku: string;
  extraAttributes: Record<string, string>;
}

/** Извлекает плоскую карту строковых значений из произвольного словаря payload. */
function readStringRecord(source: unknown): Record<string, string> {
  if (!source || typeof source !== 'object' || Array.isArray(source)) {
    return {};
  }
  const result: Record<string, string> = {};
  for (const [key, value] of Object.entries(source as Record<string, unknown>)) {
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
): string {
  const titleText = (title ?? '').trim();
  const descriptionText = (description ?? '').trim();
  if (!descriptionText) {
    return '';
  }
  if (titleText && descriptionText.toLocaleLowerCase() === titleText.toLocaleLowerCase()) {
    return '';
  }
  return descriptionText;
}

function defaultCurrencyForLocale(locale: CardLocaleCode): string {
  if (locale === 'en') {
    return 'USD';
  }
  if (locale === 'zh-CN') {
    return 'CNY';
  }
  return 'RUB';
}

function readEditableAttribute(
  key: string,
  attributes: Record<string, string>,
  facts: Record<string, string>,
  origins: Record<string, string>,
  fallbackFactKeys: string[] = [],
): string {
  if (key in attributes) {
    return attributes[key];
  }
  // Если пользователь явно очистил атрибут, не откатываемся к исходному факту.
  if (origins[`attributes.${key}`] === 'USER_INPUT') {
    return '';
  }
  for (const factKey of [key, ...fallbackFactKeys]) {
    if (facts[factKey]) {
      return facts[factKey];
    }
  }
  return '';
}

function buildInitialDraft(
  cardDetail: CardDetail,
  locale: CardLocaleCode,
  activeLocale: CardLocale | undefined,
): CardDraft {
  const payload = cardDetail.payload;
  const facts = readStringRecord(payload.facts);
  const fieldsObj =
    payload.fields && typeof payload.fields === 'object' && !Array.isArray(payload.fields)
      ? (payload.fields as Record<string, unknown>)
      : {};
  const attributes = readStringRecord(fieldsObj.attributes);
  const origins = cardDetail.field_origins ?? {};

  const fieldTitle = typeof fieldsObj.title === 'string' ? fieldsObj.title : '';
  const fieldDescription = typeof fieldsObj.description === 'string' ? fieldsObj.description : '';

  const title = (activeLocale?.title ?? fieldTitle) || cardDetail.title || '';
  const description = distinctDescription(
    title,
    activeLocale?.description ?? (fieldDescription || facts.description),
  );

  const priceCleared = origins.price === 'USER_INPUT' && !cardDetail.price;
  const priceAmount = cardDetail.price?.amount ?? (priceCleared ? '' : (facts.price ?? ''));
  const priceCurrency =
    cardDetail.price?.currency ?? facts.currency ?? defaultCurrencyForLocale(locale);

  const category =
    cardDetail.category_code === 'UNCATEGORIZED'
      ? ''
      : (cardDetail.category_path ?? facts.category ?? '');

  const brand = readEditableAttribute('brand', attributes, facts, origins);
  const sku = readEditableAttribute('sku', attributes, facts, origins, ['source_product_code']);

  const extraAttributes: Record<string, string> = {};
  for (const key of KNOWN_EXTRA_ATTRIBUTE_KEYS) {
    const value = readEditableAttribute(key, attributes, facts, origins);
    if (value || origins[`attributes.${key}`] === 'USER_INPUT') {
      extraAttributes[key] = value;
    }
  }
  for (const [key, value] of Object.entries(attributes)) {
    if (key === 'brand' || key === 'sku' || key in extraAttributes) {
      continue;
    }
    extraAttributes[key] = value;
  }

  return {
    title,
    description,
    priceAmount,
    priceCurrency,
    category,
    brand,
    sku,
    extraAttributes,
  };
}

function areDraftsEqual(left: CardDraft, right: CardDraft): boolean {
  if (
    left.title !== right.title ||
    left.description !== right.description ||
    left.priceAmount !== right.priceAmount ||
    left.priceCurrency !== right.priceCurrency ||
    left.category !== right.category ||
    left.brand !== right.brand ||
    left.sku !== right.sku
  ) {
    return false;
  }
  const leftKeys = Object.keys(left.extraAttributes);
  const rightKeys = Object.keys(right.extraAttributes);
  if (leftKeys.length !== rightKeys.length) {
    return false;
  }
  return leftKeys.every((key) => left.extraAttributes[key] === right.extraAttributes[key]);
}

function isValidPriceAmount(raw: string): boolean {
  const trimmed = raw.trim();
  if (!trimmed) {
    return true;
  }
  if (trimmed.startsWith('-') || !/\d/.test(trimmed)) {
    return false;
  }
  return /^\d[\d\s.,]*$/.test(trimmed);
}

function formatAttributeLabel(key: string, t: TFunction): string {
  const i18nKey = ATTRIBUTE_LABEL_KEYS[key];
  return i18nKey ? t(i18nKey) : key;
}

interface ProductCardPreviewProps {
  cardDetail: CardDetail;
  locale: CardLocaleCode;
  onLocaleChange: (locale: CardLocaleCode) => void;
  activeLocale: CardLocale | undefined;
  busy: boolean;
  uploadProgress: { current: number; total: number } | null;
  onReview: (decision: 'APPROVED' | 'REJECTED') => void;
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

    const patch: CardEditPatch = {};
    const fieldsPatch: Record<string, unknown> = {};
    const fieldsObj =
      cardDetail.payload.fields &&
      typeof cardDetail.payload.fields === 'object' &&
      !Array.isArray(cardDetail.payload.fields)
        ? (cardDetail.payload.fields as Record<string, unknown>)
        : {};
    const hasActiveLocale = cardDetail.locales.some((item) => item.locale === locale);
    const titleChanged = draft.title !== initialDraft.title;
    const descriptionChanged = draft.description !== initialDraft.description;

    if (titleChanged || descriptionChanged) {
      if (hasActiveLocale) {
        patch.locale_edits = {
          [locale]: {
            ...(titleChanged ? { title: draft.title } : {}),
            ...(descriptionChanged ? { description: draft.description } : {}),
          },
        };
      }
      if (titleChanged && (!hasActiveLocale || locale === 'ru' || !fieldsObj.title)) {
        fieldsPatch.title = draft.title;
      }
      if (descriptionChanged && (!hasActiveLocale || locale === 'ru' || !fieldsObj.description)) {
        fieldsPatch.description = draft.description;
      }
    }

    const attributeEdits: Record<string, string> = {};
    if (draft.brand !== initialDraft.brand) {
      attributeEdits.brand = draft.brand.trim();
    }
    if (draft.sku !== initialDraft.sku) {
      attributeEdits.sku = draft.sku.trim();
    }
    for (const key of extraAttributeKeys) {
      if (draft.extraAttributes[key] !== initialDraft.extraAttributes[key]) {
        attributeEdits[key] = draft.extraAttributes[key].trim();
      }
    }
    if (Object.keys(attributeEdits).length > 0) {
      fieldsPatch.attributes = attributeEdits;
    }

    if (Object.keys(fieldsPatch).length > 0) {
      patch.fields = fieldsPatch;
    }

    const trimmedPrice = draft.priceAmount.trim();
    const initialTrimmedPrice = initialDraft.priceAmount.trim();
    if (
      trimmedPrice !== initialTrimmedPrice ||
      (trimmedPrice !== '' && draft.priceCurrency !== initialDraft.priceCurrency)
    ) {
      if (trimmedPrice) {
        patch.price = { amount: trimmedPrice, currency: draft.priceCurrency };
      } else {
        patch.clear_price = true;
      }
    }

    const trimmedCategory = draft.category.trim();
    if (trimmedCategory !== initialDraft.category.trim()) {
      patch.category = trimmedCategory
        ? { code: 'MANUAL', path: trimmedCategory }
        : { code: 'UNCATEGORIZED', path: 'Без категории' };
    }

    void onSaveEdit(patch);
  };

  return (
    <Stack gap="lg">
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

          <Group gap="sm" mt="xs" wrap="wrap">
            <Button
              loading={busy}
              disabled={busy || isDirty}
              variant={isDirty ? 'default' : 'filled'}
              onClick={() => onReview('APPROVED')}
            >
              {t('approveCard')}
            </Button>
            <Button
              color="red"
              variant="light"
              loading={busy}
              disabled={busy}
              onClick={() => onReview('REJECTED')}
            >
              {t('rejectCard')}
            </Button>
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
