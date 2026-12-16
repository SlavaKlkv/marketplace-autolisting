import { useEffect, useState } from 'react';
import {
  Anchor,
  Badge,
  Button,
  Collapse,
  Divider,
  Group,
  Stack,
  Text,
  Tooltip,
  UnstyledButton,
} from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { CardSource, CardSourceLocation } from '../../api/cards';
import { useListPagination } from '../../hooks/useListPagination';
import { ChevronIcon } from '../ChevronIcon';
import { ListPagination } from '../ListPagination';
import { CardSourcePreviewModal } from './cardSources/CardSourcePreviewModal';
import {
  extractRowNumber,
  getRouteBadgeMeta,
  isImagePreview,
  isPdfPreview,
  SOURCES_PER_PAGE,
  toDownloadUrl,
  VISIBLE_LOCATIONS_LIMIT,
  type PreviewTarget,
  type RouteBadgeMeta,
} from './cardSources/cardSourcesHelpers';
import { PreviewEyeIcon } from './cardSources/PreviewEyeIcon';
import { useStructuredSourcePreview } from './cardSources/useStructuredSourcePreview';
import { TruncatedText } from '../TruncatedText';

interface CardSourcesPanelProps {
  sources: CardSource[];
}

export function CardSourcesPanel({ sources }: CardSourcesPanelProps) {
  const { t } = useTranslation();
  const [opened, setOpened] = useState(false);
  const [preview, setPreview] = useState<PreviewTarget | null>(null);
  const [expandedLocations, setExpandedLocations] = useState<Record<string, boolean>>({});
  const sourcesResetKey = sources.map((source) => source.document_id).join('|');
  const sourcesPagination = useListPagination(sources, SOURCES_PER_PAGE, sourcesResetKey);

  const {
    previewFailed,
    previewExpired,
    structuredLoading,
    structuredData,
    setPreviewFailed,
    setPreviewExpired,
  } = useStructuredSourcePreview(preview);

  useEffect(() => {
    setExpandedLocations({});
  }, [sourcesResetKey]);

  if (sources.length === 0) {
    return null;
  }

  const heading =
    sources.length > 1
      ? t('cardSourcesTitlePlural', { count: sources.length })
      : t('cardSourcesTitle');

  const openPreview = (source: CardSource, location?: CardSourceLocation) => {
    const url = location?.preview_url ?? source.preview_url;
    if (!url) return;
    const suffix =
      location?.page_number != null
        ? ` · ${t('cardSourcePageShort', { page: location.page_number })}`
        : location?.sheet_name
          ? ` · ${t('cardSourceSheetShort', { sheet: location.sheet_name })}`
          : '';
    const mode: PreviewTarget['mode'] = isImagePreview(source, url)
      ? 'image'
      : isPdfPreview(source)
        ? 'pdf'
        : 'structured';

    setPreviewFailed(false);
    setPreviewExpired(false);
    setPreview({
      title: `${source.filename}${suffix}`,
      url,
      downloadUrl: toDownloadUrl(source.file_url ?? source.preview_url),
      mode,
      sheetName: location?.sheet_name ?? null,
      rowNumber: extractRowNumber(location?.locator),
    });
  };

  return (
    <>
      <div className="mp-surface-subtle" style={{ padding: '12px 14px' }}>
        <UnstyledButton
          type="button"
          onClick={() => setOpened((prev) => !prev)}
          aria-expanded={opened}
          style={{ width: '100%', display: 'flex', alignItems: 'center' }}
        >
          <Group
            justify="space-between"
            align="center"
            wrap="nowrap"
            gap="sm"
            style={{ width: '100%' }}
          >
            <Group gap="xs" align="center" wrap="nowrap">
              <ChevronIcon opened={opened} />
              <Text size="sm" fw={600}>
                {heading}
              </Text>
            </Group>
            {!opened ? (
              <TruncatedText size="xs" c="dimmed" style={{ maxWidth: 200 }}>
                {`${sources[0].filename}${sources.length > 1 ? ` +${sources.length - 1}` : ''}`}
              </TruncatedText>
            ) : null}
          </Group>
        </UnstyledButton>

        <Collapse in={opened}>
          <Divider my="xs" opacity={0.4} />
          <Stack gap="sm">
            {sourcesPagination.pageItems.map((source) => {
              const directFileUrl = toDownloadUrl(source.file_url ?? source.preview_url);
              const visibleRouteBadges = source.extraction_routes
                .map((route) => ({ route, meta: getRouteBadgeMeta(route) }))
                .filter(
                  (item): item is { route: string; meta: RouteBadgeMeta } => item.meta !== null,
                );
              const hasExtraLocations = source.locations.length > VISIBLE_LOCATIONS_LIMIT;
              const isLocationsExpanded = Boolean(expandedLocations[source.document_id]);
              const visibleLocations =
                hasExtraLocations && !isLocationsExpanded
                  ? source.locations.slice(0, VISIBLE_LOCATIONS_LIMIT)
                  : source.locations;
              const hiddenLocationsCount = source.locations.length - VISIBLE_LOCATIONS_LIMIT;

              return (
                <Group
                  key={source.document_id}
                  justify="space-between"
                  align="center"
                  gap="xs"
                  wrap="wrap"
                >
                  <Group gap="xs" align="center" wrap="wrap">
                    {source.can_preview && source.preview_url ? (
                      <Tooltip label={t('cardSourcePreviewHint')} withArrow>
                        <Button
                          variant="subtle"
                          size="compact-sm"
                          px={6}
                          leftSection={<PreviewEyeIcon />}
                          onClick={() => openPreview(source)}
                          styles={{
                            label: {
                              fontWeight: 500,
                              textDecoration: 'underline',
                              textUnderlineOffset: 3,
                            },
                          }}
                        >
                          {source.filename}
                        </Button>
                      </Tooltip>
                    ) : directFileUrl ? (
                      <Anchor
                        href={directFileUrl}
                        download
                        size="sm"
                        fw={500}
                        underline="always"
                        style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}
                      >
                        {source.filename}
                        <span aria-hidden="true">↗</span>
                      </Anchor>
                    ) : (
                      <Text size="sm" fw={500}>
                        {source.filename}
                      </Text>
                    )}

                    {visibleLocations.length > 0 ? (
                      <Group
                        gap="xs"
                        align="center"
                        wrap="wrap"
                        style={
                          isLocationsExpanded
                            ? {
                                maxHeight: 168,
                                overflowY: 'auto',
                                width: '100%',
                                paddingRight: 4,
                              }
                            : undefined
                        }
                      >
                        {visibleLocations.map((loc) => {
                          const label =
                            loc.page_number != null
                              ? t('cardSourcePageShort', { page: loc.page_number })
                              : loc.sheet_name
                                ? t('cardSourceSheetShort', { sheet: loc.sheet_name })
                                : loc.locator;
                          const canOpenLoc = Boolean(source.can_preview && loc.preview_url);
                          return canOpenLoc ? (
                            <Tooltip key={loc.locator} label={t('cardSourcePreviewHint')} withArrow>
                              <UnstyledButton
                                type="button"
                                onClick={() => openPreview(source, loc)}
                                style={{ cursor: 'pointer' }}
                              >
                                <Badge
                                  size="sm"
                                  variant="light"
                                  color="blue"
                                  style={{ textTransform: 'none', cursor: 'pointer' }}
                                >
                                  {label}
                                </Badge>
                              </UnstyledButton>
                            </Tooltip>
                          ) : (
                            <Badge
                              key={loc.locator}
                              size="sm"
                              variant="light"
                              color="gray"
                              style={{ textTransform: 'none' }}
                            >
                              {label}
                            </Badge>
                          );
                        })}
                      </Group>
                    ) : null}

                    {hasExtraLocations ? (
                      <Button
                        type="button"
                        variant="subtle"
                        color="gray"
                        size="compact-xs"
                        aria-expanded={isLocationsExpanded}
                        onClick={() =>
                          setExpandedLocations((prev) => ({
                            ...prev,
                            [source.document_id]: !prev[source.document_id],
                          }))
                        }
                      >
                        {isLocationsExpanded
                          ? t('cardSourceLocationsShowLess')
                          : t('cardSourceLocationsShowMore', { count: hiddenLocationsCount })}
                      </Button>
                    ) : null}
                  </Group>

                  {visibleRouteBadges.length > 0 ? (
                    <Group gap={6} wrap="wrap">
                      {visibleRouteBadges.map(({ route, meta }) => (
                        <Tooltip key={route} label={t(meta.hintKey)} withArrow multiline maw={260}>
                          <Badge size="sm" variant="light" color={meta.color}>
                            {t(meta.labelKey)}
                          </Badge>
                        </Tooltip>
                      ))}
                    </Group>
                  ) : null}
                </Group>
              );
            })}
            <ListPagination
              page={sourcesPagination.page}
              totalPages={sourcesPagination.totalPages}
              pageSize={sourcesPagination.pageSize}
              totalItems={sourcesPagination.totalItems}
              onChange={sourcesPagination.setPage}
              onPageSizeChange={sourcesPagination.setPageSize}
              ariaLabel={heading}
            />
          </Stack>
        </Collapse>
      </div>

      <CardSourcePreviewModal
        preview={preview}
        onClose={() => setPreview(null)}
        previewExpired={previewExpired}
        previewFailed={previewFailed}
        structuredLoading={structuredLoading}
        structuredData={structuredData}
        onPreviewImageError={() => setPreviewFailed(true)}
        onSheetChange={(sheet) =>
          setPreview((prev) => (prev ? { ...prev, sheetName: sheet } : prev))
        }
      />
    </>
  );
}
