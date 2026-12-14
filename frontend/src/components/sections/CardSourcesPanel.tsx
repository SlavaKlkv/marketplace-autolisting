import { useEffect, useState } from 'react';
import {
  Anchor,
  Badge,
  Button,
  Center,
  Collapse,
  Divider,
  Group,
  Loader,
  Modal,
  ScrollArea,
  Stack,
  Table,
  Text,
  Tooltip,
  UnstyledButton,
} from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { CardSource, CardSourceLocation } from '../../api/cards';
import { useListPagination } from '../../hooks/useListPagination';
import { ListPagination } from '../ListPagination';

const SOURCES_PER_PAGE = 5;
const VISIBLE_LOCATIONS_LIMIT = 2;

interface CardSourcesPanelProps {
  sources: CardSource[];
}

interface PreviewTarget {
  title: string;
  url: string;
  downloadUrl: string | null;
  mode: 'image' | 'pdf' | 'structured';
  sheetName: string | null;
  rowNumber: number | null;
}

interface StructuredTableRow {
  row_number: number;
  cells: string[];
}

interface StructuredSection {
  title: string | null;
  paragraphs: string[];
  tables: string[][][];
}

interface StructuredPreviewData {
  kind: 'table' | 'text' | 'document' | 'pdf' | 'image';
  filename: string;
  source_format: string;
  download_url: string;
  media_url: string | null;
  sheets: string[];
  active_sheet: string | null;
  headers: string[];
  rows: StructuredTableRow[];
  total_rows: number;
  highlight_row: number | null;
  lines: string[];
  total_lines: number;
  sections: StructuredSection[];
  truncated: boolean;
}

interface RouteBadgeMeta {
  labelKey: string;
  hintKey: string;
  color: string;
}

function getRouteBadgeMeta(route: string): RouteBadgeMeta | null {
  const normalized = route.toUpperCase();
  if (normalized === 'DETERMINISTIC') {
    return null;
  }
  if (normalized === 'OCR_LAYOUT') {
    return {
      labelKey: 'extractionRouteOcr',
      hintKey: 'extractionRouteOcrHint',
      color: 'yellow',
    };
  }
  return {
    labelKey: 'extractionRouteLlm',
    hintKey: 'extractionRouteLlmHint',
    color: 'orange',
  };
}

function isImagePreview(source: CardSource, url: string): boolean {
  if (url.includes('page=')) {
    return true;
  }
  const mime = (source.mime_type ?? '').toLowerCase();
  if (mime.startsWith('image/')) {
    return true;
  }
  const fmt = (source.source_format ?? '').toUpperCase();
  return (
    fmt === 'JPEG' ||
    fmt === 'JPG' ||
    fmt === 'PNG' ||
    fmt === 'WEBP' ||
    fmt === 'TIFF' ||
    fmt === 'GIF'
  );
}

function isPdfPreview(source: CardSource): boolean {
  const mime = (source.mime_type ?? '').toLowerCase();
  const fmt = (source.source_format ?? '').toUpperCase();
  return fmt === 'PDF' || mime === 'application/pdf';
}

function extractRowNumber(locator?: string): number | null {
  if (!locator) return null;
  const match = locator.match(/row\s*[=:]\s*(\d+)/i);
  if (!match) return null;
  const parsed = Number.parseInt(match[1], 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
}

function toDownloadUrl(url: string | null): string | null {
  if (!url) return null;
  const base = url.split('?')[0];
  return `${base}?download=true`;
}

function toStructuredDataUrl(baseUrl: string, sheet: string | null, row: number | null): string {
  const cleanBase = baseUrl.split('?')[0].replace(/\/preview$/, '/preview-data');
  const params = new URLSearchParams();
  if (sheet) params.set('sheet', sheet);
  if (row != null) params.set('row', String(row));
  const qs = params.toString();
  return qs ? `${cleanBase}?${qs}` : cleanBase;
}

function ChevronIcon({ opened }: { opened: boolean }) {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      style={{
        flexShrink: 0,
        opacity: 0.7,
        transform: opened ? 'rotate(180deg)' : 'rotate(0deg)',
        transition: 'transform 150ms ease',
      }}
    >
      <path d="m6 9 6 6 6-6" />
    </svg>
  );
}

function PreviewEyeIcon() {
  return (
    <svg
      width="15"
      height="15"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      style={{ flexShrink: 0 }}
    >
      <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z" />
      <circle cx="12" cy="12" r="3" />
    </svg>
  );
}

export function CardSourcesPanel({ sources }: CardSourcesPanelProps) {
  const { t } = useTranslation();
  const [opened, setOpened] = useState(false);
  const [preview, setPreview] = useState<PreviewTarget | null>(null);
  const [previewFailed, setPreviewFailed] = useState(false);
  const [previewExpired, setPreviewExpired] = useState(false);
  const [structuredLoading, setStructuredLoading] = useState(false);
  const [structuredData, setStructuredData] = useState<StructuredPreviewData | null>(null);
  const [expandedLocations, setExpandedLocations] = useState<Record<string, boolean>>({});
  const sourcesResetKey = sources.map((source) => source.document_id).join('|');
  const sourcesPagination = useListPagination(sources, SOURCES_PER_PAGE, sourcesResetKey);

  useEffect(() => {
    setExpandedLocations({});
  }, [sourcesResetKey]);

  useEffect(() => {
    if (!preview || preview.mode !== 'structured') {
      setStructuredData(null);
      setStructuredLoading(false);
      return;
    }

    const controller = new AbortController();
    setStructuredLoading(true);
    setPreviewFailed(false);
    setPreviewExpired(false);

    const dataUrl = toStructuredDataUrl(preview.url, preview.sheetName, preview.rowNumber);
    fetch(dataUrl, { signal: controller.signal })
      .then(async (res) => {
        if (res.status === 410) {
          setPreviewExpired(true);
          setStructuredData(null);
          return;
        }
        if (!res.ok) {
          setPreviewFailed(true);
          setStructuredData(null);
          return;
        }
        const json = (await res.json()) as StructuredPreviewData;
        setStructuredData(json);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        setPreviewFailed(true);
        setStructuredData(null);
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setStructuredLoading(false);
        }
      });

    return () => controller.abort();
  }, [preview]);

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
              <Text size="xs" c="dimmed" truncate style={{ maxWidth: 200 }}>
                {sources[0].filename}
                {sources.length > 1 ? ` +${sources.length - 1}` : ''}
              </Text>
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

      <Modal
        opened={Boolean(preview)}
        onClose={() => setPreview(null)}
        title={
          preview ? (
            <Group gap="sm" align="center" wrap="wrap">
              <Text fw={600} size="sm">
                {preview.title}
              </Text>
              {preview.downloadUrl ? (
                <Anchor href={preview.downloadUrl} download size="xs">
                  {t('cardSourceOpenFile')} ↓
                </Anchor>
              ) : null}
            </Group>
          ) : null
        }
        size="xl"
        centered
      >
        {preview ? (
          previewExpired ? (
            <Text size="sm" c="dimmed">
              {t('cardSourceExpired')}
            </Text>
          ) : previewFailed ? (
            <Text size="sm" c="dimmed">
              {t('cardSourcePreviewError')}
            </Text>
          ) : preview.mode === 'image' ? (
            <img
              src={preview.url}
              alt={preview.title}
              onError={() => setPreviewFailed(true)}
              style={{
                display: 'block',
                maxWidth: '100%',
                maxHeight: '75vh',
                margin: '0 auto',
                objectFit: 'contain',
              }}
            />
          ) : preview.mode === 'pdf' ? (
            <iframe
              src={preview.url}
              title={preview.title}
              style={{ width: '100%', height: '75vh', border: 'none' }}
            />
          ) : structuredLoading ? (
            <Center py="xl">
              <Loader size="sm" />
            </Center>
          ) : structuredData?.kind === 'table' ? (
            <Stack gap="xs">
              {structuredData.sheets.length > 1 ? (
                <Group gap={6} wrap="wrap">
                  {structuredData.sheets.map((sheet) => (
                    <Button
                      key={sheet}
                      size="compact-xs"
                      variant={sheet === structuredData.active_sheet ? 'filled' : 'light'}
                      onClick={() =>
                        setPreview((prev) => (prev ? { ...prev, sheetName: sheet } : prev))
                      }
                    >
                      {sheet}
                    </Button>
                  ))}
                </Group>
              ) : null}

              <ScrollArea h="65vh" type="auto">
                <Table
                  striped
                  highlightOnHover
                  withTableBorder
                  withColumnBorders
                  stickyHeader
                  fz="xs"
                >
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th style={{ width: 44, textAlign: 'right' }}>#</Table.Th>
                      {structuredData.headers.map((header, idx) => (
                        <Table.Th key={idx} style={{ whiteSpace: 'nowrap' }}>
                          {header}
                        </Table.Th>
                      ))}
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {structuredData.rows.map((row) => {
                      const isHighlighted =
                        structuredData.highlight_row !== null &&
                        row.row_number === structuredData.highlight_row;
                      return (
                        <Table.Tr
                          key={row.row_number}
                          style={
                            isHighlighted
                              ? { backgroundColor: 'rgba(59, 130, 246, 0.16)', fontWeight: 600 }
                              : undefined
                          }
                        >
                          <Table.Td style={{ textAlign: 'right', opacity: 0.6 }}>
                            {row.row_number}
                          </Table.Td>
                          {structuredData.headers.map((_, colIdx) => (
                            <Table.Td
                              key={colIdx}
                              style={{ maxWidth: 320, whiteSpace: 'pre-wrap' }}
                            >
                              {row.cells[colIdx] ?? ''}
                            </Table.Td>
                          ))}
                        </Table.Tr>
                      );
                    })}
                  </Table.Tbody>
                </Table>
              </ScrollArea>

              {structuredData.truncated ? (
                <Text size="xs" c="dimmed">
                  {t('cardSourceTruncated')}
                </Text>
              ) : null}
            </Stack>
          ) : structuredData?.kind === 'text' ? (
            <Stack gap="xs">
              <ScrollArea h="65vh" type="auto">
                <pre
                  style={{
                    margin: 0,
                    fontSize: 12,
                    lineHeight: 1.55,
                    fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
                    whiteSpace: 'pre',
                  }}
                >
                  {structuredData.lines.map((line, idx) => (
                    <div key={idx} style={{ display: 'flex', gap: 12 }}>
                      <span
                        style={{
                          minWidth: 36,
                          textAlign: 'right',
                          opacity: 0.45,
                          userSelect: 'none',
                        }}
                      >
                        {idx + 1}
                      </span>
                      <span>{line || ' '}</span>
                    </div>
                  ))}
                </pre>
              </ScrollArea>
              {structuredData.truncated ? (
                <Text size="xs" c="dimmed">
                  {t('cardSourceTruncated')}
                </Text>
              ) : null}
            </Stack>
          ) : structuredData?.kind === 'document' ? (
            <Stack gap="xs">
              <ScrollArea h="65vh" type="auto">
                <Stack gap="md" pr="xs">
                  {structuredData.sections.map((section, secIdx) => (
                    <Stack key={secIdx} gap="xs">
                      {section.title ? (
                        <Text size="sm" fw={600}>
                          {section.title}
                        </Text>
                      ) : null}
                      {section.paragraphs.map((p, pIdx) => (
                        <Text key={pIdx} size="sm" style={{ whiteSpace: 'pre-wrap' }}>
                          {p}
                        </Text>
                      ))}
                      {section.tables.map((tbl, tIdx) => (
                        <Table key={tIdx} withTableBorder withColumnBorders striped fz="xs">
                          <Table.Tbody>
                            {tbl.map((row, rIdx) => (
                              <Table.Tr key={rIdx}>
                                {row.map((cell, cIdx) => (
                                  <Table.Td key={cIdx}>{cell}</Table.Td>
                                ))}
                              </Table.Tr>
                            ))}
                          </Table.Tbody>
                        </Table>
                      ))}
                    </Stack>
                  ))}
                </Stack>
              </ScrollArea>
              {structuredData.truncated ? (
                <Text size="xs" c="dimmed">
                  {t('cardSourceTruncated')}
                </Text>
              ) : null}
            </Stack>
          ) : null
        ) : null}
      </Modal>
    </>
  );
}
