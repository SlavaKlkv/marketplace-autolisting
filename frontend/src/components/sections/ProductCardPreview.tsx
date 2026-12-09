import { useEffect, useState } from 'react';
import { Badge, Button, Group, SegmentedControl, Stack, Text, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { CardDetail, CardLocale, CardLocaleCode, CardMedia } from '../../api/client';
import { getApprovalStatusMeta } from '../../utils/statusLabels';

/** Извлекает плоскую карту строковых фактов из payload карточки. */
function readFactMap(payload: Record<string, unknown>): Record<string, string> {
  const facts = payload.facts;
  if (!facts || typeof facts !== 'object' || Array.isArray(facts)) {
    return {};
  }
  const result: Record<string, string> = {};
  for (const [key, value] of Object.entries(facts as Record<string, unknown>)) {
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
): string | null {
  const titleText = (title ?? '').trim();
  const descriptionText = (description ?? '').trim();
  if (!descriptionText) {
    return null;
  }
  if (titleText && descriptionText.toLocaleLowerCase() === titleText.toLocaleLowerCase()) {
    return null;
  }
  return descriptionText;
}

function resolveDefaultMediaId(media: CardMedia[]): string | null {
  if (media.length === 0) {
    return null;
  }
  const primary = media.find((item) => item.is_primary && !item.is_excluded);
  return (primary ?? media[0]).id;
}

interface ProductCardPreviewProps {
  cardDetail: CardDetail;
  locale: CardLocaleCode;
  onLocaleChange: (locale: CardLocaleCode) => void;
  activeLocale: CardLocale | undefined;
  busy: boolean;
  onReview: (decision: 'APPROVED' | 'REJECTED') => void;
}

/** Нейтральный витринный предпросмотр товарной карточки для проверки и модерации. */
export function ProductCardPreview({
  cardDetail,
  locale,
  onLocaleChange,
  activeLocale,
  busy,
  onReview,
}: ProductCardPreviewProps) {
  const { t } = useTranslation();
  const approvalMeta = getApprovalStatusMeta(cardDetail.approval_status, t);
  const facts = readFactMap(cardDetail.payload);

  const marketplace =
    typeof cardDetail.payload.marketplace === 'string' ? cardDetail.payload.marketplace.trim() : '';

  const displayTitle = activeLocale?.title ?? cardDetail.title ?? t('cardUntitled');
  const localizedDescription = distinctDescription(
    displayTitle,
    activeLocale?.description ?? facts.description,
  );
  const originalTitle = activeLocale?.original_title ?? facts.title ?? null;
  const originalDescription = distinctDescription(
    originalTitle,
    activeLocale?.original_description ?? facts.description,
  );

  const categoryText = cardDetail.category_path ?? facts.category ?? null;
  const priceText = cardDetail.price
    ? `${cardDetail.price.amount} ${cardDetail.price.currency}`
    : (facts.price ?? null);
  const brandText = facts.brand ?? null;
  const skuText = facts.sku ?? facts.source_product_code ?? null;

  const specRows: [string, string][] = (
    [
      [t('factLabelSku'), skuText],
      [t('factLabelBrand'), brandText],
      [t('factLabelPrice'), priceText],
      [t('factLabelCategory'), categoryText],
    ] as const
  ).filter((pair): pair is [string, string] => Boolean(pair[1]));

  const [selectedMediaId, setSelectedMediaId] = useState<string | null>(() =>
    resolveDefaultMediaId(cardDetail.media),
  );

  useEffect(() => {
    setSelectedMediaId(resolveDefaultMediaId(cardDetail.media));
  }, [cardDetail.card_id, cardDetail.media]);

  const activeMedia =
    cardDetail.media.find((item) => item.id === selectedMediaId) ?? cardDetail.media[0] ?? null;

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
            {categoryText ?? t('categoryNotSet')}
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

      {/* Основная витринная сетка: галерея слева + данные и действия справа */}
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: '20px',
          alignItems: 'flex-start',
        }}
      >
        {/* Левая колонка: медиа-галерея */}
        <Stack gap="xs" style={{ flex: '0 0 260px', maxWidth: '100%' }}>
          <div
            className="mp-surface-subtle"
            style={{
              minHeight: '200px',
              padding: '16px',
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'center',
              alignItems: 'center',
              textAlign: 'center',
              gap: '8px',
            }}
          >
            {activeMedia ? (
              <>
                <Group gap="xs" justify="center" wrap="wrap">
                  {activeMedia.is_primary ? (
                    <Badge size="xs" variant="light">
                      {t('mediaPrimary')}
                    </Badge>
                  ) : null}
                  {activeMedia.is_excluded ? (
                    <Badge size="xs" color="gray" variant="light">
                      {t('mediaExcluded')}
                    </Badge>
                  ) : null}
                </Group>
                <Text size="sm" fw={500} style={{ wordBreak: 'break-all' }}>
                  {activeMedia.storage_key}
                </Text>
                {activeMedia.width && activeMedia.height ? (
                  <Text size="xs" c="dimmed">
                    {activeMedia.width} × {activeMedia.height}
                    {activeMedia.mime_type ? ` · ${activeMedia.mime_type}` : ''}
                  </Text>
                ) : activeMedia.mime_type ? (
                  <Text size="xs" c="dimmed">
                    {activeMedia.mime_type}
                  </Text>
                ) : null}
              </>
            ) : (
              <>
                <Text size="sm" fw={500} c="dimmed">
                  {t('mediaNoPhoto')}
                </Text>
                <Text size="xs" c="dimmed">
                  {t('mediaEmpty')}
                </Text>
              </>
            )}
          </div>

          {cardDetail.media.length > 1 ? (
            <Group gap={6} wrap="wrap">
              {cardDetail.media.map((item, idx) => {
                const isSelected = activeMedia?.id === item.id;
                return (
                  <Button
                    key={item.id}
                    size="compact-xs"
                    variant={isSelected ? 'filled' : 'default'}
                    onClick={() => setSelectedMediaId(item.id)}
                  >
                    #{idx + 1}
                    {item.is_primary ? ' ★' : ''}
                  </Button>
                );
              })}
            </Group>
          ) : null}
        </Stack>

        {/* Правая колонка: заголовок, цена, метаданные, описание, модерация */}
        <Stack gap="sm" style={{ flex: '1 1 260px', minWidth: 0 }}>
          <Title order={3} size="h3">
            {displayTitle}
          </Title>

          {priceText ? (
            <Text size="xl" fw={700}>
              {priceText}
            </Text>
          ) : (
            <div>
              <Badge color="gray" variant="light" size="md">
                {t('priceNotSet')}
              </Badge>
            </div>
          )}

          {brandText || skuText ? (
            <Group gap="md" wrap="wrap">
              {brandText ? (
                <Text size="sm" c="dimmed">
                  {t('factLabelBrand')}:{' '}
                  <Text span c="var(--text)" fw={500}>
                    {brandText}
                  </Text>
                </Text>
              ) : null}
              {skuText ? (
                <Text size="sm" c="dimmed">
                  {t('factLabelSku')}:{' '}
                  <Text span c="var(--text)" fw={500}>
                    {skuText}
                  </Text>
                </Text>
              ) : null}
            </Group>
          ) : null}

          {localizedDescription ? (
            <Stack gap={4} mt={4}>
              <Text size="xs" fw={600} c="dimmed" tt="uppercase">
                {t('descriptionHeading')}
              </Text>
              <Text size="sm" style={{ whiteSpace: 'pre-line' }}>
                {localizedDescription}
              </Text>
            </Stack>
          ) : null}

          <Group gap="sm" mt="xs" wrap="wrap">
            <Button loading={busy} onClick={() => onReview('APPROVED')}>
              {t('approveCard')}
            </Button>
            <Button color="red" variant="light" loading={busy} onClick={() => onReview('REJECTED')}>
              {t('rejectCard')}
            </Button>
          </Group>
        </Stack>
      </div>

      {/* Характеристики */}
      {specRows.length > 0 ? (
        <Stack gap={6}>
          <Text fw={600} size="sm">
            {t('specsHeading')}
          </Text>
          {specRows.map(([label, value]) => (
            <Group
              key={label}
              justify="space-between"
              gap="sm"
              className="mp-surface-subtle"
              p="xs"
            >
              <Text size="sm" c="dimmed">
                {label}
              </Text>
              <Text size="sm" fw={500} ta="right">
                {value}
              </Text>
            </Group>
          ))}
        </Stack>
      ) : null}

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
