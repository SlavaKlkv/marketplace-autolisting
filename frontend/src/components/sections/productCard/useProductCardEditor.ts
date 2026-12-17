import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type {
  CardDetail,
  CardLocale,
  CardLocaleCode,
  RegeneratableCardField,
} from '../../../api/client';
import {
  areDraftsEqual,
  buildCardEditPatch,
  buildInitialDraft,
  isValidPriceAmount,
  resolveEffectiveFieldOrigin,
  type CardDraft,
  type CardEditPatch,
} from '../productCardDraft';

export interface UseProductCardEditorParams {
  cardDetail: CardDetail;
  locale: CardLocaleCode;
  activeLocale: CardLocale | undefined;
  translatingLocales: readonly CardLocaleCode[];
  busy: boolean;
  regeneratingFields?: readonly RegeneratableCardField[];
  onLocaleChange: (locale: CardLocaleCode) => void;
  onDirtyChange?: (dirty: boolean) => void;
  onSaveEdit: (patch: CardEditPatch) => Promise<boolean>;
}

export function useProductCardEditor({
  cardDetail,
  locale,
  activeLocale,
  translatingLocales,
  busy,
  regeneratingFields = [],
  onLocaleChange,
  onDirtyChange,
  onSaveEdit,
}: UseProductCardEditorParams) {
  const { t } = useTranslation();

  const initialDraft = useMemo(
    () => buildInitialDraft(cardDetail, locale, activeLocale),
    [cardDetail, locale, activeLocale],
  );

  const [prevInitialDraft, setPrevInitialDraft] = useState<CardDraft>(initialDraft);
  const [draft, setDraft] = useState<CardDraft>(initialDraft);
  const [priceError, setPriceError] = useState<string | null>(null);
  const [saveNotice, setSaveNotice] = useState<string | null>(null);
  const [categorySuggestionOrigin, setCategorySuggestionOrigin] = useState<string | null>(null);

  if (prevInitialDraft !== initialDraft) {
    setPrevInitialDraft(initialDraft);
    setDraft(initialDraft);
    setPriceError(null);
    setCategorySuggestionOrigin(null);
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

  const effectiveOrigin = (fieldKey: string, currentOrigin: string | undefined) =>
    resolveEffectiveFieldOrigin(cardDetail, draft, initialDraft, fieldKey, currentOrigin);

  const initialCategory = initialDraft.category.trim();
  const currentCategory = draft.category.trim();
  const categoryOrigin =
    categorySuggestionOrigin && currentCategory && currentCategory !== initialCategory
      ? categorySuggestionOrigin
      : effectiveOrigin(
          'category',
          cardDetail.category_code !== 'UNCATEGORIZED'
            ? cardDetail.field_origins?.category
            : undefined,
        );

  const handleReset = () => {
    setDraft(initialDraft);
    setPriceError(null);
    setCategorySuggestionOrigin(null);
  };

  const handleCategoryChange = (value: string) => {
    setCategorySuggestionOrigin(null);
    setDraft((current) => ({ ...current, category: value }));
  };

  const handleCategorySuggestionSelect = (path: string, origin: string | undefined) => {
    setCategorySuggestionOrigin(origin ?? null);
    setDraft((current) => ({ ...current, category: path }));
  };

  const handleSave = () => {
    if (!isValidPriceAmount(draft.priceAmount)) {
      setPriceError('priceInvalidError');
      return;
    }
    setPriceError(null);
    const patch = buildCardEditPatch(cardDetail, locale, draft, initialDraft);
    void (async () => {
      const saved = await onSaveEdit(patch);
      if (saved !== false) {
        setSaveNotice('cardSaved');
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
      setPriceError('priceInvalidError');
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

  const extraAttributeKeys = Object.keys(draft.extraAttributes);

  return {
    draft,
    setDraft,
    initialDraft,
    isDirty,
    priceError: priceError ? t(priceError) : null,
    setPriceError,
    saveNotice: saveNotice ? t(saveNotice) : null,
    setSaveNotice,
    isLocaleTranslating,
    isLocaleMissing,
    isFullCardTranslating,
    isFieldTranslating,
    titleTranslating,
    descriptionTranslating,
    categoryTranslating,
    titleDisabled,
    descriptionDisabled,
    categoryDisabled,
    effectiveOrigin,
    categoryOrigin,
    handleCategoryChange,
    handleCategorySuggestionSelect,
    handleReset,
    handleSave,
    handleLocaleSwitch,
    extraAttributeKeys,
  };
}
