import { useMemo, useRef, type ReactNode } from 'react';
import { Stack } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type {
  CardDetail,
  CardLocale,
  CardLocaleCode,
  RegeneratableCardField,
} from '../../api/client';
import { getApprovalStatusMeta } from '../../utils/statusLabels';
import { StatusBanner } from '../StatusBanner';
import { CardSaveBar } from './CardSaveBar';
import { CardSourcesPanel } from './CardSourcesPanel';
import type { CardEditPatch } from './productCardDraft';
import { readLocalizedCategorySuggestions } from './productCard/categorySuggestions';
import { ProductCardMainFields } from './productCard/ProductCardMainFields';
import { ProductCardPreviewHeader } from './productCard/ProductCardPreviewHeader';
import { ProductCardSpecsFields } from './productCard/ProductCardSpecsFields';
import {
  useProductCardEditorEffects,
  useProductCardTouchNavigation,
} from './productCard/useProductCardEditorEffects';
import { useProductCardEditor } from './productCard/useProductCardEditor';
import { useProductCardMeta } from './productCard/useProductCardMeta';

export type { CardEditPatch };

interface ProductCardPreviewProps {
  cardDetail: CardDetail;
  locale: CardLocaleCode;
  onLocaleChange: (locale: CardLocaleCode) => void;
  activeLocale: CardLocale | undefined;
  translatingLocales?: readonly CardLocaleCode[];
  busy: boolean;
  /** Идёт именно сохранение правок — спиннер показывает только кнопка «Сохранить». */
  saving?: boolean;
  uploadProgress: { current: number; total: number } | null;
  onPreviousCard?: () => void;
  onNextCard?: () => void;
  onDirtyChange?: (dirty: boolean) => void;
  onSaveEdit: (patch: CardEditPatch) => Promise<boolean>;
  onRegenerateField?: (field: RegeneratableCardField) => void;
  regeneratingFields?: readonly RegeneratableCardField[];
  regeneratedField?: RegeneratableCardField | null;
  onDismissRegeneratedField?: () => void;
  /** Слот сразу после поля описания (регенерация текста / история версий). */
  afterDescription?: ReactNode;
  onUploadPhotos: (files: File[]) => void;
  onSetPrimaryPhoto: (mediaId: string) => void;
  onDeletePhoto: (mediaId: string) => void;
  fxRates?: Record<string, string> | null;
  fxBase?: string | null;
  fxLoading?: boolean;
  fxNotice?: {
    tone: 'success' | 'error';
    messageKey: string;
    options?: Record<string, number>;
    durationMs?: number;
  } | null;
  onDismissFxNotice?: () => void;
  onRefreshFx?: (baseCurrency: string) => void;
}

/** Редактируемая карточка товара для проверки, загрузки фотографий и модерации. */
export function ProductCardPreview({
  cardDetail,
  locale,
  onLocaleChange,
  activeLocale,
  translatingLocales = [],
  busy,
  saving = false,
  uploadProgress,
  onPreviousCard,
  onNextCard,
  onDirtyChange,
  onSaveEdit,
  onRegenerateField,
  regeneratingFields = [],
  regeneratedField = null,
  onDismissRegeneratedField,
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
  const { currencyOptions, minorUnitsByCode } = useProductCardMeta();
  const approvalMeta = getApprovalStatusMeta(cardDetail.approval_status, t);

  const marketplace =
    typeof cardDetail.payload.marketplace === 'string' ? cardDetail.payload.marketplace.trim() : '';

  const editor = useProductCardEditor({
    cardDetail,
    locale,
    activeLocale,
    translatingLocales,
    busy,
    regeneratingFields,
    onLocaleChange,
    onDirtyChange,
    onSaveEdit,
  });

  const currencyChoices = useMemo(() => {
    const unique = new Set(currencyOptions);
    if (editor.draft.priceCurrency) {
      unique.add(editor.draft.priceCurrency);
    }
    return Array.from(unique);
  }, [currencyOptions, editor.draft.priceCurrency]);

  const previewRef = useRef<HTMLDivElement | null>(null);
  useProductCardEditorEffects(previewRef, editor.isDirty, {
    isDirty: editor.isDirty,
    busy,
    save: editor.handleSave,
    reset: editor.handleReset,
  });

  const touchHandlers = useProductCardTouchNavigation(
    busy,
    editor.isDirty,
    onPreviousCard,
    onNextCard,
  );

  return (
    <Stack ref={previewRef} gap="lg" {...touchHandlers}>
      <ProductCardPreviewHeader
        approvalLabel={approvalMeta.label}
        approvalColor={approvalMeta.color}
        marketplace={marketplace}
        categoryDraft={editor.draft.category}
        categoryOrigin={editor.categoryOrigin}
        locale={locale}
        busy={busy}
        isLocaleTranslating={editor.isLocaleTranslating}
        isLocaleMissing={editor.isLocaleMissing}
        onLocaleSwitch={editor.handleLocaleSwitch}
      />

      <ProductCardMainFields
        cardDetail={cardDetail}
        draft={editor.draft}
        setDraft={editor.setDraft}
        busy={busy}
        isDirty={editor.isDirty}
        uploadProgress={uploadProgress}
        priceError={editor.priceError}
        setPriceError={editor.setPriceError}
        currencyChoices={currencyChoices}
        minorUnitsByCode={minorUnitsByCode}
        fxRates={fxRates}
        fxBase={fxBase}
        fxLoading={fxLoading}
        fxNotice={fxNotice}
        onDismissFxNotice={onDismissFxNotice}
        onRefreshFx={onRefreshFx}
        effectiveOrigin={editor.effectiveOrigin}
        titleTranslating={editor.titleTranslating}
        descriptionTranslating={editor.descriptionTranslating}
        titleDisabled={editor.titleDisabled}
        descriptionDisabled={editor.descriptionDisabled}
        onRegenerateField={onRegenerateField}
        regeneratingFields={regeneratingFields}
        regeneratedField={regeneratedField}
        onDismissRegeneratedField={onDismissRegeneratedField}
        afterDescription={afterDescription}
        onUploadPhotos={onUploadPhotos}
        onSetPrimaryPhoto={onSetPrimaryPhoto}
        onDeletePhoto={onDeletePhoto}
      />

      <ProductCardSpecsFields
        cardDetail={cardDetail}
        localizedCategorySuggestions={readLocalizedCategorySuggestions(activeLocale)}
        draft={editor.draft}
        setDraft={editor.setDraft}
        busy={busy}
        categoryTranslating={editor.categoryTranslating}
        categoryDisabled={editor.categoryDisabled}
        categoryOrigin={editor.categoryOrigin}
        onCategoryChange={editor.handleCategoryChange}
        onCategorySuggestionSelect={editor.handleCategorySuggestionSelect}
        effectiveOrigin={editor.effectiveOrigin}
        isFieldTranslating={editor.isFieldTranslating}
        isFullCardTranslating={editor.isFullCardTranslating}
        extraAttributeKeys={editor.extraAttributeKeys}
      />

      <CardSaveBar
        visible={editor.isDirty}
        busy={busy}
        loading={saving}
        onSave={editor.handleSave}
        onReset={editor.handleReset}
      />

      {editor.saveNotice ? (
        <StatusBanner message={editor.saveNotice} onDismiss={() => editor.setSaveNotice(null)} />
      ) : null}

      <CardSourcesPanel sources={cardDetail.sources ?? []} />
    </Stack>
  );
}
