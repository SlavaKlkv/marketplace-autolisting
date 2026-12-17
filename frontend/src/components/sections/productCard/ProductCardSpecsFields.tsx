import { Loader, SimpleGrid, Stack, Text, Textarea, TextInput } from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { CardDetail } from '../../../api/client';
import { formatAttributeLabel, type CardDraft } from '../productCardDraft';
import { readCategorySuggestions, type LocalizedCategorySuggestions } from './categorySuggestions';
import { CategorySuggestionsToggle } from './CategorySuggestionsToggle';
import { renderFieldLabel } from './fieldOriginLabel';

interface ProductCardSpecsFieldsProps {
  cardDetail: CardDetail;
  /** Локализованные пути вариантов категории для активной локали карточки. */
  localizedCategorySuggestions?: LocalizedCategorySuggestions | null;
  draft: CardDraft;
  setDraft: React.Dispatch<React.SetStateAction<CardDraft>>;
  busy: boolean;
  categoryTranslating: boolean;
  categoryDisabled: boolean;
  categoryOrigin: string | undefined;
  onCategoryChange: (value: string) => void;
  onCategorySuggestionSelect: (path: string, origin: string | undefined) => void;
  effectiveOrigin: (fieldKey: string, currentOrigin: string | undefined) => string | undefined;
  isFieldTranslating: (key: string) => boolean;
  isFullCardTranslating: boolean;
  extraAttributeKeys: string[];
}

export function ProductCardSpecsFields({
  cardDetail,
  localizedCategorySuggestions,
  draft,
  setDraft,
  busy,
  categoryTranslating,
  categoryDisabled,
  categoryOrigin,
  onCategoryChange,
  onCategorySuggestionSelect,
  effectiveOrigin,
  isFieldTranslating,
  isFullCardTranslating,
  extraAttributeKeys,
}: ProductCardSpecsFieldsProps) {
  const { t } = useTranslation();
  const [expandedAttributeKey, setExpandedAttributeKey] = useState<string | null>(null);

  return (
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
            leftSection={categoryTranslating ? <Loader size={14} aria-hidden="true" /> : undefined}
            disabled={categoryDisabled}
            onChange={(event) => {
              onCategoryChange(event.currentTarget.value);
            }}
          />
          <CategorySuggestionsToggle
            suggestions={readCategorySuggestions(cardDetail.payload, localizedCategorySuggestions)}
            selectedPath={draft.category}
            busy={busy}
            onSelect={(path, origin) => onCategorySuggestionSelect(path, origin)}
          />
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
            <Textarea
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
              autosize={expandedAttributeKey === key}
              minRows={1}
              rows={1}
              leftSection={attrTranslating ? <Loader size={14} aria-hidden="true" /> : undefined}
              disabled={attrDisabled}
              onFocus={() => setExpandedAttributeKey(key)}
              onBlur={() => setExpandedAttributeKey(null)}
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
  );
}
