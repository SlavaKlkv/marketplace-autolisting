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
import { useTranslation } from 'react-i18next';

import type { PreviewTarget, StructuredPreviewData } from './cardSourcesHelpers';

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
  );
}
