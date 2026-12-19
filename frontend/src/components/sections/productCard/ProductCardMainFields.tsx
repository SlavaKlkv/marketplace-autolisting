import type { ReactNode } from 'react';
import {
  ActionIcon,
  Button,
  Group,
  Loader,
  NativeSelect,
  Stack,
  Text,
  TextInput,
  Textarea,
  Tooltip,
} from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { CardDetail, RegeneratableCardField } from '../../../api/client';
import { StatusBanner } from '../../StatusBanner';
import { CardPhotoGallery } from '../CardPhotoGallery';
import { renderFieldLabel } from './fieldOriginLabel';
import { RegeneratedNotice } from './RegeneratedNotice';
import { convertAmountByFx } from './convertAmountByFx';
import type { CardDraft } from '../productCardDraft';

interface ProductCardMainFieldsProps {
  cardDetail: CardDetail;
  draft: CardDraft;
  setDraft: React.Dispatch<React.SetStateAction<CardDraft>>;
  busy: boolean;
  isDirty: boolean;
  uploadProgress: { current: number; total: number } | null;
  priceError: string | null;
  setPriceError: (value: string | null) => void;
  currencyChoices: string[];
  minorUnitsByCode: Record<string, number>;
  fxRates?: Record<string, string> | null;
  fxBase?: string | null;
  fxLoading: boolean;
  fxNotice?: {
    tone: 'success' | 'error';
    messageKey: string;
    options?: Record<string, number>;
    durationMs?: number;
  } | null;
  onDismissFxNotice?: () => void;
  onRefreshFx?: (baseCurrency: string) => void;
  effectiveOrigin: (fieldKey: string, currentOrigin: string | undefined) => string | undefined;
  titleTranslating: boolean;
  descriptionTranslating: boolean;
  titleDisabled: boolean;
  descriptionDisabled: boolean;
  onRegenerateField?: (field: RegeneratableCardField) => void;
  regeneratingFields: readonly RegeneratableCardField[];
  regeneratedField: RegeneratableCardField | null;
  onDismissRegeneratedField?: () => void;
  afterDescription?: ReactNode;
  onUploadPhotos: (files: File[]) => void;
  onSetPrimaryPhoto: (mediaId: string) => void;
  onDeletePhoto: (mediaId: string) => void;
}

export function ProductCardMainFields({
  cardDetail,
  draft,
  setDraft,
  busy,
  isDirty,
  uploadProgress,
  priceError,
  setPriceError,
  currencyChoices,
  minorUnitsByCode,
  fxRates,
  fxBase,
  fxLoading,
  fxNotice,
  onDismissFxNotice,
  onRefreshFx,
  effectiveOrigin,
  titleTranslating,
  descriptionTranslating,
  titleDisabled,
  descriptionDisabled,
  onRegenerateField,
  regeneratingFields,
  regeneratedField,
  onDismissRegeneratedField,
  afterDescription,
  onUploadPhotos,
  onSetPrimaryPhoto,
  onDeletePhoto,
}: ProductCardMainFieldsProps) {
  const { t } = useTranslation();

  return (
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
            <Text component="label" htmlFor={`card-title-${cardDetail.card_id}`} size="sm" fw={500}>
              {renderFieldLabel(
                t('factLabelTitle'),
                effectiveOrigin('title', cardDetail.field_origins?.title),
                t,
              )}
            </Text>
            <Group gap={6} align="center" wrap="nowrap">
              {regeneratedField === 'title' ? (
                <RegeneratedNotice
                  message={t('cardFieldRegenerated')}
                  onDismiss={onDismissRegeneratedField}
                />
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
          <Textarea
            id={`card-title-${cardDetail.card_id}`}
            placeholder={titleTranslating ? t('cardLocaleTranslating') : t('titlePlaceholder')}
            autosize
            minRows={1}
            maxRows={4}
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
            message={t(fxNotice.messageKey, fxNotice.options)}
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
                <RegeneratedNotice
                  message={t('cardFieldRegenerated')}
                  onDismiss={onDismissRegeneratedField}
                />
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
  );
}
