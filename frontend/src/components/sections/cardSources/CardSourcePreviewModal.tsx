import {
  Anchor,
  Button,
  Center,
  Group,
  Loader,
  Modal,
  ScrollArea,
  Stack,
  Table,
  Text,
} from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import type {
  PreviewTarget,
  StructuredBlock,
  StructuredPreviewData,
  StructuredSection,
} from './cardSourcesHelpers';

function SourceImage({ src, alt, errorLabel }: { src: string; alt: string; errorLabel: string }) {
  const [failed, setFailed] = useState(false);
  if (failed) {
    return (
      <Text size="xs" c="dimmed" style={{ padding: '6px 0' }}>
        {errorLabel}
      </Text>
    );
  }
  return (
    <img
      src={src}
      alt={alt}
      loading="lazy"
      onError={() => setFailed(true)}
      style={{
        display: 'block',
        maxWidth: '100%',
        maxHeight: '50vh',
        margin: '4px auto',
        objectFit: 'contain',
        borderRadius: 8,
      }}
    />
  );
}

/**
 * Проверяет, нужно ли показывать PDF-предпросмотр ссылкой вместо `<iframe>`.
 * На iOS (Safari и WebView Telegram) встроенный просмотр PDF в iframe не работает:
 * окно остаётся пустым, поэтому там отдаём явную ссылку на открытие/скачивание.
 */
function shouldUsePdfLinkFallback(): boolean {
  if (typeof navigator === 'undefined') {
    return false;
  }
  const ua = navigator.userAgent || '';
  return (
    /iPad|iPhone|iPod/.test(ua) ||
    (ua.includes('Macintosh') && navigator.maxTouchPoints > 1) ||
    (typeof window !== 'undefined' && window.matchMedia?.('(max-width: 768px)').matches)
  );
}

interface PdfPreviewProps {
  url: string;
  title: string;
  downloadUrl: string | null;
}

function PdfPreview({ url, title, downloadUrl }: PdfPreviewProps) {
  const { t } = useTranslation();
  if (shouldUsePdfLinkFallback()) {
    return (
      <Stack gap="sm" align="center" py="xl">
        <Text size="sm" c="dimmed" ta="center">
          {t('cardSourcePdfMobileHint')}
        </Text>
        <Button component="a" href={url} target="_blank" rel="noopener noreferrer" variant="light">
          {t('cardSourceOpenInNewTab')}
        </Button>
        {downloadUrl ? (
          <Anchor href={downloadUrl} download size="sm">
            {t('cardSourceOpenFile')} ↓
          </Anchor>
        ) : null}
      </Stack>
    );
  }
  return (
    <iframe src={url} title={title} style={{ width: '100%', height: '75vh', border: 'none' }} />
  );
}

function sectionBlocks(section: StructuredSection): StructuredBlock[] {
  if (section.blocks && section.blocks.length > 0) {
    return section.blocks;
  }
  return section.paragraphs.map((text) => ({ kind: 'paragraph' as const, text }));
}

interface CardSourcePreviewModalProps {
  preview: PreviewTarget | null;
  onClose: () => void;
  previewExpired: boolean;
  previewFailed: boolean;
  structuredLoading: boolean;
  structuredData: StructuredPreviewData | null;
  onPreviewImageError: () => void;
  onSheetChange: (sheet: string) => void;
}

export function CardSourcePreviewModal({
  preview,
  onClose,
  previewExpired,
  previewFailed,
  structuredLoading,
  structuredData,
  onPreviewImageError,
  onSheetChange,
}: CardSourcePreviewModalProps) {
  const { t } = useTranslation();

  return (
    <Modal
      opened={Boolean(preview)}
      onClose={onClose}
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
            onError={onPreviewImageError}
            style={{
              display: 'block',
              maxWidth: '100%',
              maxHeight: '75vh',
              margin: '0 auto',
              objectFit: 'contain',
            }}
          />
        ) : preview.mode === 'pdf' ? (
          <PdfPreview url={preview.url} title={preview.title} downloadUrl={preview.downloadUrl} />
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
                    onClick={() => onSheetChange(sheet)}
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
                          <Table.Td key={colIdx} style={{ maxWidth: 320, whiteSpace: 'pre-wrap' }}>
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
                    {sectionBlocks(section).map((block, blockIdx) => {
                      if (block.kind !== 'image') {
                        return (
                          <Text key={`p-${blockIdx}`} size="sm" style={{ whiteSpace: 'pre-wrap' }}>
                            {block.text}
                          </Text>
                        );
                      }
                      const imageUrl =
                        block.image_index != null
                          ? structuredData.images?.[block.image_index]
                          : undefined;
                      if (!imageUrl) {
                        return null;
                      }
                      return (
                        <SourceImage
                          key={`img-${blockIdx}`}
                          src={imageUrl}
                          alt={t('cardSourceImageAlt', {
                            index: (block.image_index ?? 0) + 1,
                            filename: structuredData.filename,
                          })}
                          errorLabel={t('cardSourceImageError')}
                        />
                      );
                    })}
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
  );
}
