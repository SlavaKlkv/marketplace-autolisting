import { useState } from 'react';
import {
  Anchor,
  Badge,
  Button,
  Collapse,
  Divider,
  Group,
  Modal,
  Stack,
  Text,
  Tooltip,
  UnstyledButton,
} from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { CardSource, CardSourceLocation } from '../../api/cards';

interface CardSourcesPanelProps {
  sources: CardSource[];
}

interface PreviewTarget {
  title: string;
  url: string;
  fileUrl: string | null;
  isImage: boolean;
}

interface RouteBadgeMeta {
  labelKey: string;
  hintKey: string;
  color: string;
}

function getRouteBadgeMeta(route: string): RouteBadgeMeta {
  const normalized = route.toUpperCase();
  if (normalized === 'DETERMINISTIC') {
    return {
      labelKey: 'extractionRouteDeterministic',
      hintKey: 'extractionRouteDeterministicHint',
      color: 'teal',
    };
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
    setPreviewFailed(false);
    setPreview({
      title: `${source.filename}${suffix}`,
      url,
      fileUrl: source.file_url ?? source.preview_url,
      isImage: isImagePreview(source, url),
    });
  };

  return (
    <>
      <div className="mp-surface-subtle" style={{ padding: '12px 14px' }}>
        <UnstyledButton
          type="button"
          onClick={(event) => {
            if (opened) {
              event.currentTarget.blur();
            }
            setOpened((prev) => !prev);
          }}
          aria-expanded={opened}
          style={{ width: '100%' }}
        >
          <Group justify="space-between" align="center" wrap="nowrap" gap="sm">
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
            {sources.map((source) => {
              const directFileUrl = source.file_url ?? source.preview_url;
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
                        target="_blank"
                        rel="noopener noreferrer"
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

                    {source.locations.map((loc) => {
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

                  <Group gap={6} wrap="wrap">
                    {source.extraction_routes.map((route) => {
                      const meta = getRouteBadgeMeta(route);
                      return (
                        <Tooltip key={route} label={t(meta.hintKey)} withArrow multiline maw={260}>
                          <Badge size="sm" variant="light" color={meta.color}>
                            {t(meta.labelKey)}
                          </Badge>
                        </Tooltip>
                      );
                    })}
                  </Group>
                </Group>
              );
            })}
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
              {preview.fileUrl ? (
                <Anchor href={preview.fileUrl} target="_blank" rel="noopener noreferrer" size="xs">
                  {t('cardSourceOpenFile')} ↗
                </Anchor>
              ) : null}
            </Group>
          ) : null
        }
        size="xl"
        centered
      >
        {preview ? (
          previewFailed ? (
            <Text size="sm" c="dimmed">
              {t('cardSourcePreviewError')}
            </Text>
          ) : preview.isImage ? (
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
          ) : (
            <iframe
              src={preview.url}
              title={preview.title}
              style={{ width: '100%', height: '75vh', border: 'none' }}
            />
          )
        ) : null}
      </Modal>
    </>
  );
}
