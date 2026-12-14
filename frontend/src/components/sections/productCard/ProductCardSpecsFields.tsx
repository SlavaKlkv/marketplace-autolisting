import { Button, Group, Loader, SimpleGrid, Stack, Text, TextInput } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { CardDetail } from '../../../api/client';
import { formatAttributeLabel, type CardDraft } from '../productCardDraft';
import { readCategorySuggestions } from './categorySuggestions';
import { renderFieldLabel } from './fieldOriginLabel';

interface ProductCardSpecsFieldsProps {
  cardDetail: CardDetail;
  draft: CardDraft;
  setDraft: React.Dispatch<React.SetStateAction<CardDraft>>;
  busy: boolean;
  categoryTranslating: boolean;
  categoryDisabled: boolean;
  categoryOrigin: string | undefined;
  effectiveOrigin: (fieldKey: string, currentOrigin: string | undefined) => string | undefined;
  isFieldTranslating: (key: string) => boolean;
  isFullCardTranslating: boolean;
  extraAttributeKeys: string[];
}

export function ProductCardSpecsFields({
  cardDetail,
  draft,
  setDraft,
  busy,
  categoryTranslating,
  categoryDisabled,
  categoryOrigin,
  effectiveOrigin,
  isFieldTranslating,
  isFullCardTranslating,
  extraAttributeKeys,
}: ProductCardSpecsFieldsProps) {
  const { t } = useTranslation();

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
  );
}
