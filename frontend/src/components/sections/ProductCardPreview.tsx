import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import {
  ActionIcon,
  Badge,
  Button,
  Group,
  Loader,
  NativeSelect,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  Textarea,
  Tooltip,
} from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';

import type {
  CardDetail,
  CardLocale,
  CardLocaleCode,
  RegeneratableCardField,
} from '../../api/client';
import { fetchMeta } from '../../api/meta';
import { getApprovalStatusMeta } from '../../utils/statusLabels';
import { StatusBanner } from '../StatusBanner';
import { CardPhotoGallery } from './CardPhotoGallery';
import { CardSourcesPanel } from './CardSourcesPanel';
import { CardSaveBar } from './CardSaveBar';
import {
  areDraftsEqual,
  buildCardEditPatch,
  buildInitialDraft,
  formatAttributeLabel,
  isValidPriceAmount,
  resolveEffectiveFieldOrigin,
  type CardDraft,
  type CardEditPatch,
} from './productCardDraft';

export type { CardEditPatch };

interface ProductCardPreviewProps {
  cardDetail: CardDetail;
  locale: CardLocaleCode;
  onLocaleChange: (locale: CardLocaleCode) => void;
  activeLocale: CardLocale | undefined;
  translatingLocales?: readonly CardLocaleCode[];
  busy: boolean;
  uploadProgress: { current: number; total: number } | null;
  onPreviousCard?: () => void;
  onNextCard?: () => void;
  onDirtyChange?: (dirty: boolean) => void;
  onSaveEdit: (patch: CardEditPatch) => Promise<boolean>;
  onRegenerateField?: (field: RegeneratableCardField) => void;
  regeneratingFields?: readonly RegeneratableCardField[];
  regeneratingAll?: boolean;
  regeneratedField?: RegeneratableCardField | null;
  /** Слот сразу после поля описания (регенерация текста / история версий). */
  afterDescription?: ReactNode;
  onUploadPhotos: (files: File[]) => void;
  onSetPrimaryPhoto: (mediaId: string) => void;
  onDeletePhoto: (mediaId: string) => void;
  fxRates?: Record<string, string> | null;
  fxBase?: string | null;
  fxLoading?: boolean;
  fxNotice?: { tone: 'success' | 'error'; message: string; durationMs?: number } | null;
  onDismissFxNotice?: () => void;
  onRefreshFx?: (baseCurrency: string) => void;
}

function convertAmountByFx(
  amountRaw: string,
  fromCurrency: string,
  toCurrency: string,
  fxBase: string | null | undefined,
  fxRates: Record<string, string> | null | undefined,
  minorUnitsByCode: Record<string, number>,
): string | null {
  if (!amountRaw.trim() || !fromCurrency || !toCurrency || fromCurrency === toCurrency) {
    return null;
  }
  const normalized = Number(amountRaw.trim().replace(/\s+/g, '').replace(',', '.'));
  if (!Number.isFinite(normalized) || normalized < 0 || !fxRates) {
    return null;
  }
  const from = fromCurrency.toUpperCase();
  const to = toCurrency.toUpperCase();
  const base = fxBase?.toUpperCase();
  let rate: number | null = null;
  if (base === from && fxRates[to]) {
    rate = Number(fxRates[to]);
  } else if (fxRates[from] && fxRates[to]) {
    const fromRate = Number(fxRates[from]);
    const toRate = Number(fxRates[to]);
    if (Number.isFinite(fromRate) && fromRate > 0 && Number.isFinite(toRate) && toRate > 0) {
      rate = toRate / fromRate;
    }
  }
  if (rate === null || !Number.isFinite(rate) || rate <= 0) {
    return null;
  }
  const digits = minorUnitsByCode[to] ?? 2;
  return (normalized * rate).toFixed(digits);
}

interface CategorySuggestionItem {
  code: string;
  path: string;
  origin: string;
  source_domain?: string | null;
}

function readCategorySuggestions(payload: Record<string, unknown>): CategorySuggestionItem[] {
  const category = payload.category;
  if (!category || typeof category !== 'object' || Array.isArray(category)) return [];
  const raw = (category as Record<string, unknown>).suggestions;
  if (!Array.isArray(raw)) return [];
  return raw.filter(
    (item): item is CategorySuggestionItem =>
      Boolean(item) &&
      typeof item === 'object' &&
      typeof (item as Record<string, unknown>).path === 'string' &&
      Boolean((item as Record<string, unknown>).path),
  );
}

function fieldOriginMeta(
  origin: string | undefined,
  t: (key: string) => string,
): { label: string; color: string } | null {
  switch (origin) {
    case 'EXTERNAL_WEB':
      return { label: t('categoryOriginExternalWeb'), color: 'teal' };
    case 'GENERATED':
      return { label: t('categoryOriginGenerated'), color: 'violet' };
    case 'DETERMINISTIC':
      return { label: t('categoryOriginDeterministic'), color: 'blue' };
    case 'SOURCE_DOCUMENT':
      return { label: t('categoryOriginSourceDocument'), color: 'gray' };
    case 'USER_INPUT':
      return { label: t('categoryOriginUserInput'), color: 'green' };
    default:
      return null;
  }
}

function renderFieldLabel(text: string, origin: string | undefined, t: (key: string) => string) {
  const meta = fieldOriginMeta(origin, t);
  if (!meta) return text;
  return (
    <Group
      gap={6}
      component="span"
      display="inline-flex"
      align="center"
      wrap="wrap"
      style={{ maxWidth: '100%' }}
    >
      <span>{text}</span>
      <Badge color={meta.color} variant="light" size="xs" style={{ flexShrink: 0 }}>
        {meta.label}
      </Badge>
    </Group>
  );
}

/** Редактируемая карточка товара для проверки, загрузки фотографий и модерации. */
export function ProductCardPreview({
  cardDetail,
  locale,
  onLocaleChange,
  activeLocale,
  translatingLocales = [],
  busy,
  uploadProgress,
  onPreviousCard,
  onNextCard,
  onDirtyChange,
  onSaveEdit,
  onRegenerateField,
  regeneratingFields = [],
  regeneratingAll = false,
  regeneratedField = null,
  afterDescription,
  onUploadPhotos,
  onSetPrimaryPhoto,
  onDeletePhoto,
  fxRates,
  fxBase,
  fxLoading = false,
  fxNotice = null,
  onDismissFxNotice,
  onRefreshFx,
}: ProductCardPreviewProps) {
  const { t } = useTranslation();
  const { data: meta } = useQuery({ queryKey: ['meta'], queryFn: fetchMeta });
  const currencyOptions = useMemo(
    () => (meta?.currencies ?? []).map((item) => item.code),
    [meta?.currencies],
  );
  const minorUnitsByCode = useMemo(() => {
    const map: Record<string, number> = {};
    for (const item of meta?.currencies ?? []) {
      map[item.code] = item.minor_units;
    }
    return map;
  }, [meta?.currencies]);
  const approvalMeta = getApprovalStatusMeta(cardDetail.approval_status, t);

  const marketplace =
    typeof cardDetail.payload.marketplace === 'string' ? cardDetail.payload.marketplace.trim() : '';

  const initialDraft = useMemo(
    () => buildInitialDraft(cardDetail, locale, activeLocale),
    [cardDetail, locale, activeLocale],
  );

  const [prevInitialDraft, setPrevInitialDraft] = useState<CardDraft>(initialDraft);
  const [draft, setDraft] = useState<CardDraft>(initialDraft);
  const [priceError, setPriceError] = useState<string | null>(null);

  if (prevInitialDraft !== initialDraft) {
    setPrevInitialDraft(initialDraft);
    setDraft(initialDraft);
    setPriceError(null);
  }

  const isDirty = !areDraftsEqual(draft, initialDraft);

  const isLocaleTranslating = translatingLocales.includes(locale);
  const isLocaleMissing = activeLocale?.locale !== locale;
  const pendingTranslationKeys = useMemo(() => {
    if (isLocaleMissing) {
      return null;
    }
    const raw = activeLocale?.fields?.pending_translations;
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
      return new Set<string>();
    }
    return new Set(Object.keys(raw as Record<string, unknown>));
  }, [activeLocale, isLocaleMissing]);

  const isFullCardTranslating = isLocaleMissing && isLocaleTranslating;

  const isFieldTranslating = (key: string): boolean => {
    if (isLocaleMissing) {
      return false;
    }
    return Boolean(pendingTranslationKeys?.has(key));
  };

  const titleTranslating = isFieldTranslating('title');
  const descriptionTranslating = isFieldTranslating('description');
  const categoryTranslating = isFieldTranslating('category_path');
  const titleDisabled =
    busy || regeneratingFields.includes('title') || titleTranslating || isFullCardTranslating;
  const descriptionDisabled =
    busy ||
    regeneratingFields.includes('description') ||
    descriptionTranslating ||
    isFullCardTranslating;
  const categoryDisabled = busy || categoryTranslating || isFullCardTranslating;

  const [saveNotice, setSaveNotice] = useState<string | null>(null);

  useEffect(() => {
    setSaveNotice(null);
  }, [cardDetail.card_id]);

  useEffect(() => {
    if (isDirty) {
      setSaveNotice(null);
    }
  }, [isDirty]);

  useEffect(() => {
    onDirtyChange?.(isDirty);
  }, [isDirty, onDirtyChange]);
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
    const unique = new Set(currencyOptions);
    if (draft.priceCurrency) {
      unique.add(draft.priceCurrency);
    }
    return Array.from(unique);
  }, [currencyOptions, draft.priceCurrency]);

  const extraAttributeKeys = Object.keys(draft.extraAttributes);

  const effectiveOrigin = (fieldKey: string, currentOrigin: string | undefined) =>
    resolveEffectiveFieldOrigin(cardDetail, draft, initialDraft, fieldKey, currentOrigin);

  const categoryOrigin = effectiveOrigin(
    'category',
    cardDetail.category_code !== 'UNCATEGORIZED' ? cardDetail.field_origins?.category : undefined,
  );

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
    void (async () => {
      const saved = await onSaveEdit(patch);
      if (saved !== false) {
        setSaveNotice(t('cardSaved'));
      }
    })();
  };

  const handleLocaleSwitch = (nextLocale: CardLocaleCode) => {
    if (nextLocale === locale || busy) {
      return;
    }
    if (!isDirty) {
      onLocaleChange(nextLocale);
      return;
    }
    if (!isValidPriceAmount(draft.priceAmount)) {
      setPriceError(t('priceInvalidError'));
      return;
    }
    setPriceError(null);
    const patch = buildCardEditPatch(cardDetail, locale, draft, initialDraft);
    void (async () => {
      const saved = await onSaveEdit(patch);
      if (saved !== false) {
        onLocaleChange(nextLocale);
      }
    })();
  };

  const previewRef = useRef<HTMLDivElement | null>(null);
  const shortcutsRef = useRef({
    isDirty,
    busy,
    save: handleSave,
    reset: handleReset,
  });
  shortcutsRef.current = {
    isDirty,
    busy,
    save: handleSave,
    reset: handleReset,
  };

  // Предупреждение браузера при закрытии вкладки с несохранёнными правками карточки.
  useEffect(() => {
    if (!isDirty) return;
    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', handleBeforeUnload);
    return () => window.removeEventListener('beforeunload', handleBeforeUnload);
  }, [isDirty]);

  // Горячие клавиши редактора: Cmd/Ctrl+S сохраняет, Escape сбрасывает черновик и снимает фокус с поля.
  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      const { isDirty: dirty, busy: isBusy, save, reset } = shortcutsRef.current;
      const isSave = (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's';
      if (isSave) {
        if (dirty && !isBusy) {
          event.preventDefault();
          save();
        }
        return;
      }

      if (event.key === 'Escape') {
        const active = document.activeElement;
        const isInsidePreview =
          active instanceof HTMLElement && previewRef.current?.contains(active);
        const isEditableField =
          active instanceof HTMLInputElement ||
          active instanceof HTMLTextAreaElement ||
          active instanceof HTMLSelectElement;

        if (dirty && !isBusy) {
          event.preventDefault();
          reset();
          if (isInsidePreview && isEditableField) {
            active.blur();
          }
        } else if (isInsidePreview && isEditableField) {
          event.preventDefault();
          active.blur();
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  return (
    <Stack
      ref={previewRef}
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
          <Group gap={6} wrap="wrap">
            <Text size="xs" c="dimmed">
              {draft.category.trim() || t('categoryNotSet')}
            </Text>
            {(() => {
              const meta = draft.category.trim() ? fieldOriginMeta(categoryOrigin, t) : null;
              return meta ? (
                <Badge color={meta.color} variant="light" size="xs">
                  {meta.label}
                </Badge>
              ) : null;
            })()}
          </Group>
        </Stack>

        <Stack gap={4} align="flex-end">
          <SegmentedControl
            aria-label={t('cardLocaleLabel')}
            size="xs"
            value={locale}
            disabled={busy}
            onChange={(value) => handleLocaleSwitch(value as CardLocaleCode)}
            data={[
              { label: 'RU', value: 'ru' },
              { label: 'EN', value: 'en' },
              { label: '中文', value: 'zh-CN' },
            ]}
          />
          {isLocaleTranslating && isLocaleMissing ? (
            <Group gap={6} align="center" wrap="nowrap" role="status" aria-live="polite">
              <Loader size={12} aria-hidden="true" />
              <Text size="xs" c="dimmed">
                {t('cardLocaleTranslating')}
              </Text>
            </Group>
          ) : null}
        </Stack>
      </Group>

      {/* Основная витринная сетка: интерактивная фото-зона слева + редактируемые поля справа */}
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: '20px',
          alignItems: 'flex-start',
          minWidth: 0,
          maxWidth: '100%',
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
          <Stack gap={4}>
            <Group justify="space-between" align="center" gap="xs" wrap="wrap">
              <Text
                component="label"
                htmlFor={`card-title-${cardDetail.card_id}`}
                size="sm"
                fw={500}
              >
                {renderFieldLabel(
                  t('factLabelTitle'),
                  effectiveOrigin('title', cardDetail.field_origins?.title),
                  t,
                )}
              </Text>
              <Group gap={6} align="center" wrap="nowrap">
                {regeneratedField === 'title' ? (
                  <span className="mp-field-status" role="status" aria-live="polite">
                    <span className="mp-field-status-dot" aria-hidden="true" />
                    {t('cardFieldRegenerated')}
                  </span>
                ) : null}
                {onRegenerateField ? (
                  <Tooltip label={t('regenerateTitleAria')} withArrow>
                    <ActionIcon
                      type="button"
                      size="sm"
                      variant="subtle"
                      aria-label={t('regenerateTitleAria')}
                      disabled={busy || isDirty || regeneratingFields.includes('title')}
                      loading={regeneratingFields.includes('title')}
                      onClick={() => onRegenerateField('title')}
                    >
                      <span aria-hidden="true">↻</span>
                    </ActionIcon>
                  </Tooltip>
                ) : null}
              </Group>
            </Group>
            <TextInput
              id={`card-title-${cardDetail.card_id}`}
              placeholder={titleTranslating ? t('cardLocaleTranslating') : t('titlePlaceholder')}
              value={titleTranslating ? '' : draft.title}
              leftSection={titleTranslating ? <Loader size={14} aria-hidden="true" /> : undefined}
              disabled={titleDisabled}
              onChange={(event) => {
                const value = event.currentTarget.value;
                setDraft((current) => ({ ...current, title: value }));
              }}
            />
          </Stack>

          <Group gap="xs" align="flex-end" wrap="wrap">
            <TextInput
              style={{ flex: '1 1 140px', minWidth: 0 }}
              label={renderFieldLabel(
                t('priceAmountLabel'),
                effectiveOrigin('price', cardDetail.field_origins?.price),
                t,
              )}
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
              w={104}
              style={{ flexShrink: 0 }}
              label={t('priceCurrencyLabel')}
              data={currencyChoices}
              value={draft.priceCurrency}
              disabled={busy}
              onChange={(event) => {
                const nextCurrency = event.currentTarget.value;
                event.currentTarget.blur();
                setPriceError(null);
                setDraft((current) => {
                  const converted = convertAmountByFx(
                    current.priceAmount,
                    current.priceCurrency,
                    nextCurrency,
                    fxBase,
                    fxRates,
                    minorUnitsByCode,
                  );
                  return {
                    ...current,
                    priceCurrency: nextCurrency,
                    priceAmount: converted ?? current.priceAmount,
                  };
                });
              }}
            />
            {onRefreshFx ? (
              <Button
                variant="default"
                size="sm"
                style={{ flexShrink: 0 }}
                loading={fxLoading}
                disabled={busy}
                onClick={() => onRefreshFx(draft.priceCurrency)}
              >
                {t('fxRefreshButton')}
              </Button>
            ) : null}
          </Group>

          {fxNotice ? (
            <StatusBanner
              message={fxNotice.message}
              tone={fxNotice.tone}
              durationMs={fxNotice.durationMs}
              onDismiss={() => onDismissFxNotice?.()}
            />
          ) : null}

          <Stack gap={4}>
            <Group justify="space-between" align="center" gap="xs" wrap="wrap">
              <Text
                component="label"
                htmlFor={`card-description-${cardDetail.card_id}`}
                size="sm"
                fw={500}
              >
                {renderFieldLabel(
                  t('descriptionHeading'),
                  effectiveOrigin('description', cardDetail.field_origins?.description),
                  t,
                )}
              </Text>
              <Group gap={6} align="center" wrap="nowrap">
                {regeneratedField === 'description' ? (
                  <span className="mp-field-status" role="status" aria-live="polite">
                    <span className="mp-field-status-dot" aria-hidden="true" />
                    {t('cardFieldRegenerated')}
                  </span>
                ) : null}
                {onRegenerateField ? (
                  <Tooltip label={t('regenerateDescriptionAria')} withArrow>
                    <ActionIcon
                      type="button"
                      size="sm"
                      variant="subtle"
                      aria-label={t('regenerateDescriptionAria')}
                      disabled={busy || isDirty || regeneratingFields.includes('description')}
                      loading={regeneratingFields.includes('description')}
                      onClick={() => onRegenerateField('description')}
                    >
                      <span aria-hidden="true">↻</span>
                    </ActionIcon>
                  </Tooltip>
                ) : null}
              </Group>
            </Group>
            <Textarea
              id={`card-description-${cardDetail.card_id}`}
              placeholder={
                descriptionTranslating ? t('cardLocaleTranslating') : t('descriptionPlaceholder')
              }
              autosize
              minRows={3}
              maxRows={10}
              value={descriptionTranslating ? '' : draft.description}
              leftSection={
                descriptionTranslating ? <Loader size={14} aria-hidden="true" /> : undefined
              }
              leftSectionProps={
                descriptionTranslating
                  ? { style: { alignItems: 'flex-start', paddingTop: 10 } }
                  : undefined
              }
              disabled={descriptionDisabled}
              onChange={(event) => {
                const value = event.currentTarget.value;
                setDraft((current) => ({ ...current, description: value }));
              }}
            />
          </Stack>

          {afterDescription}
        </Stack>
      </div>

      {/* Редактируемые характеристики */}
      <Stack gap="xs">
        <Text fw={600} size="sm">
          {t('specsHeading')}
        </Text>
        <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
          <Stack gap={4}>
            <TextInput
              label={renderFieldLabel(t('factLabelCategory'), categoryOrigin, t)}
              placeholder={
                categoryTranslating ? t('cardLocaleTranslating') : t('categoryPlaceholder')
              }
              value={categoryTranslating ? '' : draft.category}
              leftSection={
                categoryTranslating ? <Loader size={14} aria-hidden="true" /> : undefined
              }
              disabled={categoryDisabled}
              onChange={(event) => {
                const value = event.currentTarget.value;
                setDraft((current) => ({ ...current, category: value }));
              }}
            />
            {(() => {
              const suggestions = readCategorySuggestions(cardDetail.payload);
              if (suggestions.length <= 1) return null;
              return (
                <Group gap={4} wrap="wrap">
                  <Text size="xs" c="dimmed">
                    {t('categorySuggestionsLabel')}
                  </Text>
                  {suggestions.map((item) => (
                    <Button
                      key={`${item.origin}-${item.path}`}
                      type="button"
                      variant={draft.category.trim() === item.path ? 'filled' : 'default'}
                      size="compact-xs"
                      disabled={busy}
                      styles={{
                        root: {
                          maxWidth: '100%',
                          height: 'auto',
                          minHeight: 24,
                          paddingBlock: 3,
                        },
                        label: {
                          whiteSpace: 'normal',
                          textAlign: 'left',
                          overflowWrap: 'anywhere',
                        },
                      }}
                      onClick={() => setDraft((current) => ({ ...current, category: item.path }))}
                    >
                      {item.source_domain ? `${item.path} (${item.source_domain})` : item.path}
                    </Button>
                  ))}
                </Group>
              );
            })()}
          </Stack>
          <TextInput
            label={renderFieldLabel(
              t('factLabelBrand'),
              effectiveOrigin(
                'attributes.brand',
                cardDetail.field_origins?.['attributes.brand'] ?? cardDetail.field_origins?.brand,
              ),
              t,
            )}
            placeholder={t('fieldPlaceholderEmpty')}
            value={draft.brand}
            disabled={busy}
            onChange={(event) => {
              const value = event.currentTarget.value;
              setDraft((current) => ({ ...current, brand: value }));
            }}
          />
          <TextInput
            label={renderFieldLabel(
              t('factLabelSku'),
              effectiveOrigin(
                'attributes.sku',
                cardDetail.field_origins?.['attributes.sku'] ??
                  cardDetail.field_origins?.['attributes.source_product_code'],
              ),
              t,
            )}
            placeholder={t('fieldPlaceholderEmpty')}
            value={draft.sku}
            disabled={busy}
            onChange={(event) => {
              const value = event.currentTarget.value;
              setDraft((current) => ({ ...current, sku: value }));
            }}
          />
          {extraAttributeKeys.map((key) => {
            const isTranslatableAttr = key !== 'model_code';
            const attrTranslating = isTranslatableAttr && isFieldTranslating(`attr:${key}`);
            const attrDisabled =
              busy || attrTranslating || (isTranslatableAttr && isFullCardTranslating);
            return (
              <TextInput
                key={key}
                label={renderFieldLabel(
                  formatAttributeLabel(key, t),
                  effectiveOrigin(
                    `attributes.${key}`,
                    cardDetail.field_origins?.[`attributes.${key}`],
                  ),
                  t,
                )}
                placeholder={
                  attrTranslating ? t('cardLocaleTranslating') : t('fieldPlaceholderEmpty')
                }
                value={attrTranslating ? '' : draft.extraAttributes[key]}
                leftSection={attrTranslating ? <Loader size={14} aria-hidden="true" /> : undefined}
                disabled={attrDisabled}
                onChange={(event) => {
                  const value = event.currentTarget.value;
                  setDraft((current) => ({
                    ...current,
                    extraAttributes: { ...current.extraAttributes, [key]: value },
                  }));
                }}
              />
            );
          })}
        </SimpleGrid>
      </Stack>

      <CardSaveBar
        visible={isDirty}
        busy={busy}
        loading={busy && !regeneratingAll}
        onSave={handleSave}
        onReset={handleReset}
      />

      {saveNotice ? (
        <StatusBanner message={saveNotice} onDismiss={() => setSaveNotice(null)} />
      ) : null}

      {/* Источники карточки (свёрнуты по умолчанию) */}
      <CardSourcesPanel sources={cardDetail.sources ?? []} />
    </Stack>
  );
}
