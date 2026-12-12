import type { TFunction } from 'i18next';

import type { CardDetail, CardLocale, CardLocaleCode } from '../../api/client';

/** Валюты цены в редакторе: локали (RUB/USD/CNY) + факты каталогов (EUR/KZT). */
export const CURRENCY_OPTIONS: string[] = ['RUB', 'USD', 'CNY', 'EUR', 'KZT'];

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

export interface CardDraft {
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
export function readStringRecord(source: unknown): Record<string, string> {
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
export function distinctDescription(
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

export function buildInitialDraft(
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

  const localeCategoryPath =
    typeof activeLocale?.fields?.category_path === 'string' &&
    activeLocale.fields.category_path.trim()
      ? activeLocale.fields.category_path
      : undefined;
  const category =
    cardDetail.category_code === 'UNCATEGORIZED'
      ? ''
      : (localeCategoryPath ?? cardDetail.category_path ?? facts.category ?? '');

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

export function areDraftsEqual(left: CardDraft, right: CardDraft): boolean {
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

export function isValidPriceAmount(raw: string): boolean {
  const trimmed = raw.trim();
  if (!trimmed) {
    return true;
  }
  if (trimmed.startsWith('-') || !/\d/.test(trimmed)) {
    return false;
  }
  return /^\d[\d\s.,]*$/.test(trimmed);
}

export function formatAttributeLabel(key: string, t: TFunction): string {
  const i18nKey = ATTRIBUTE_LABEL_KEYS[key];
  return i18nKey ? t(i18nKey) : key;
}

export function buildCardEditPatch(
  cardDetail: CardDetail,
  locale: CardLocaleCode,
  draft: CardDraft,
  initialDraft: CardDraft,
): CardEditPatch {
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
  for (const key of Object.keys(draft.extraAttributes)) {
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

  return patch;
}
