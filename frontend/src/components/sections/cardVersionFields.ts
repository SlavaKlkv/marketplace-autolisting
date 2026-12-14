import type { TFunction } from 'i18next';

import type { CardDetail, CardLocale, CardLocaleCode } from '../../api/client';

export interface VersionFieldDiff {
  key: string;
  label: string;
  versionValue: string;
  currentValue: string;
  isDifferent: boolean;
}

const CHANGE_SOURCE_KEYS: Record<string, string> = {
  GENERATION: 'cardVersionSourceGeneration',
  MANUAL_EDIT: 'cardVersionSourceManualEdit',
  USER_EDIT: 'cardVersionSourceManualEdit',
  USER_LOCALE_EDIT: 'cardVersionSourceManualEdit',
  FX_CHANGE: 'cardVersionSourceFxChange',
  REGENERATE: 'cardVersionSourceRegenerate',
  USER_REGENERATE: 'cardVersionSourceRegenerate',
  FACTS_UPDATE: 'cardVersionSourceRegenerate',
  RESTORE: 'cardVersionSourceRestore',
  FIELD_REVIEW: 'cardVersionSourceFieldReview',
  FIELD_REVIEW_ACCEPT: 'cardVersionSourceFieldReview',
  FIELD_REVIEW_ACCEPT_SUITABLE: 'cardVersionSourceFieldReview',
  CLARIFICATION: 'cardVersionSourceClarification',
  USER_REQUEST: 'cardVersionSourceClarification',
  USER_MEDIA_UPLOAD: 'cardVersionSourceMedia',
  USER_MEDIA_DELETE: 'cardVersionSourceMedia',
  MEDIA_MATCH: 'cardVersionSourceMedia',
  PRODUCT_MATCH: 'cardVersionSourceMatch',
};

export const EDITABLE_VERSION_FIELDS = [
  'title',
  'short_description',
  'description',
  'bullets',
  'price',
  'category',
  'attributes',
] as const;

/** Переводит технический код источника изменения в человекочитаемую подпись. */
export function formatChangeSource(source: string, t: TFunction): string {
  const key = CHANGE_SOURCE_KEYS[source];
  return key ? t(key) : source;
}

/** Форматирует ISO-дату создания версии с учётом локали интерфейса. */
export function formatVersionDate(iso: string | undefined | null, language: string): string {
  if (!iso) {
    return '';
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  try {
    return new Intl.DateTimeFormat(language || 'ru', {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    }).format(date);
  } catch {
    return date.toISOString().slice(0, 16).replace('T', ' ');
  }
}

function findLocale(detail: CardDetail, locale: CardLocaleCode): CardLocale | undefined {
  return detail.locales.find((item) => item.locale === locale) ?? detail.locales[0];
}

function asString(value: unknown): string {
  if (typeof value === 'string') {
    return value.trim();
  }
  if (typeof value === 'number' || typeof value === 'boolean') {
    return String(value);
  }
  return '';
}

function formatBullets(value: unknown): string {
  if (!Array.isArray(value)) {
    return '';
  }
  return value
    .map((item) => asString(item))
    .filter(Boolean)
    .map((item) => `• ${item}`)
    .join('\n');
}

function formatPrice(detail: CardDetail): string {
  const raw = detail.payload.price as { amount?: unknown; currency?: unknown } | null | undefined;
  const price = raw ?? detail.price;
  if (!price) {
    return '';
  }
  const amount = asString(price.amount);
  const currency = asString(price.currency);
  return [amount, currency].filter(Boolean).join(' ');
}

function formatFx(detail: CardDetail): string {
  const fx = detail.payload.fx as
    | {
        base?: unknown;
        source?: unknown;
        rates?: Record<string, unknown>;
        snapshot_fingerprint?: unknown;
      }
    | null
    | undefined;
  if (!fx || typeof fx !== 'object') {
    return '';
  }
  const parts: string[] = [];
  const base = asString(fx.base);
  if (base) {
    parts.push(`Base: ${base}`);
  }
  if (fx.rates && typeof fx.rates === 'object') {
    const rateEntries = Object.entries(fx.rates)
      .filter(([, val]) => val !== null && val !== undefined && String(val).trim() !== '')
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([cur, val]) => `${cur}: ${String(val)}`);
    if (rateEntries.length > 0) {
      parts.push(rateEntries.join(' · '));
    }
  }
  const fp = asString(fx.snapshot_fingerprint);
  if (parts.length === 0 && fp) {
    parts.push(fp.slice(0, 8));
  }
  return parts.join(' | ');
}

function formatCategory(detail: CardDetail): string {
  const cat = detail.payload.category as { path?: unknown; code?: unknown } | null | undefined;
  const path = asString(cat?.path ?? detail.category_path);
  const code = asString(cat?.code ?? detail.category_code);
  if (path && code && path !== code) {
    return `${path} (${code})`;
  }
  return path || code;
}

function formatAttributes(detail: CardDetail): string {
  const attrs = detail.payload.attributes;
  if (!attrs || typeof attrs !== 'object') {
    return '';
  }
  if (Array.isArray(attrs)) {
    return attrs
      .map((item) => {
        if (item && typeof item === 'object') {
          const rec = item as Record<string, unknown>;
          const name = asString(rec.name ?? rec.key ?? rec.code);
          const val = asString(rec.value ?? rec.val);
          return name && val ? `${name}: ${val}` : name || val;
        }
        return asString(item);
      })
      .filter(Boolean)
      .join('\n');
  }
  return Object.entries(attrs as Record<string, unknown>)
    .filter(([, val]) => val !== null && val !== undefined && String(val).trim() !== '')
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([key, val]) => `${key}: ${typeof val === 'object' ? JSON.stringify(val) : String(val)}`)
    .join('\n');
}

function extractFieldValue(detail: CardDetail, locale: CardLocaleCode, key: string): string {
  const loc = findLocale(detail, locale);
  const locFields = (loc?.fields ?? {}) as Record<string, unknown>;
  switch (key) {
    case 'title':
      return asString(loc?.title ?? detail.payload.title ?? detail.title);
    case 'short_description':
      return asString(locFields.short_description ?? detail.payload.short_description);
    case 'description':
      return asString(loc?.description ?? detail.payload.description);
    case 'bullets':
      return formatBullets(locFields.bullets ?? detail.payload.bullets);
    case 'price':
      return formatPrice(detail);
    case 'fx':
      return formatFx(detail);
    case 'category':
      return formatCategory(detail);
    case 'attributes':
      return formatAttributes(detail);
    default:
      return asString(detail.payload[key]);
  }
}

const ORDERED_FIELDS: ReadonlyArray<{ key: string; labelKey: string }> = [
  { key: 'title', labelKey: 'cardVersionFieldTitle' },
  { key: 'short_description', labelKey: 'cardVersionFieldShortDescription' },
  { key: 'description', labelKey: 'cardVersionFieldDescription' },
  { key: 'bullets', labelKey: 'cardVersionFieldBullets' },
  { key: 'price', labelKey: 'cardVersionFieldPrice' },
  { key: 'fx', labelKey: 'cardVersionFieldFx' },
  { key: 'category', labelKey: 'cardVersionFieldCategory' },
  { key: 'attributes', labelKey: 'cardVersionFieldAttributes' },
];

/** Строит список полей исторической версии в сравнении с текущей карточкой. */
export function buildVersionFieldDiffs(
  versionDetail: CardDetail,
  currentDetail: CardDetail,
  locale: CardLocaleCode,
  t: TFunction,
): VersionFieldDiff[] {
  return ORDERED_FIELDS.map(({ key, labelKey }) => {
    const versionValue = extractFieldValue(versionDetail, locale, key);
    const currentValue = extractFieldValue(currentDetail, locale, key);
    return {
      key,
      label: t(labelKey),
      versionValue,
      currentValue,
      isDifferent: versionValue !== currentValue,
    };
  }).filter((item) => item.versionValue !== '' || item.currentValue !== '');
}
