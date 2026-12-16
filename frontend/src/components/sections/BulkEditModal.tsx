import { useMemo, useState } from 'react';
import {
  Badge,
  Button,
  Group,
  Modal,
  Select,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
} from '@mantine/core';
import { useTranslation } from 'react-i18next';

import { applyBulkCards, previewBulkCards, type BulkPreviewResult } from '../../api/hardening';
import { useConfirmDialog } from '../../hooks/useConfirmDialog';
import { StatusBanner } from '../StatusBanner';
import { TruncatedText } from '../TruncatedText';

const CURRENCY_OPTIONS = ['USD', 'EUR', 'RUB', 'CNY', 'GBP'];

interface BulkEditModalProps {
  opened: boolean;
  selectedIds: string[];
  cardTitles?: Record<string, string>;
  onClose: () => void;
  onApplied: (appliedCount: number) => void;
  onCancelled?: () => void;
}

export function BulkEditModal({
  opened,
  selectedIds,
  cardTitles = {},
  onClose,
  onApplied,
  onCancelled,
}: BulkEditModalProps) {
  const { t } = useTranslation();
  const [field, setField] = useState<'price' | 'title' | 'description'>('price');
  const [value, setValue] = useState<string>('');
  const [currency, setCurrency] = useState<string>('USD');
  const [preview, setPreview] = useState<BulkPreviewResult | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [applyLoading, setApplyLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { confirm, dialog } = useConfirmDialog();

  const editableFields = useMemo(
    () => [
      { value: 'price', label: t('bulkEditFieldPrice') },
      { value: 'title', label: t('bulkEditFieldTitle') },
      { value: 'description', label: t('bulkEditFieldDescription') },
    ],
    [t],
  );

  const fieldLabels: Record<string, string> = useMemo(
    () => ({
      currency: t('bulkEditFieldCurrency'),
      price: t('bulkEditFieldPrice'),
      title: t('bulkEditFieldTitle'),
      description: t('bulkEditFieldDescription'),
    }),
    [t],
  );

  const buildPatches = (): Record<string, Record<string, unknown>> => {
    const patches: Record<string, Record<string, unknown>> = {};
    const trimmed = value.trim();
    for (const id of selectedIds) {
      if (field === 'price') {
        patches[id] = { price: trimmed, currency };
      } else {
        patches[id] = { [field]: trimmed };
      }
    }
    return patches;
  };

  const handlePreview = async () => {
    setError(null);
    setPreviewLoading(true);
    try {
      const result = await previewBulkCards(buildPatches(), false);
      setPreview(result);
    } catch {
      setError(t('bulkEditPreviewError'));
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleApply = async () => {
    if (!canPreview) return;
    const ok = await confirm({
      title: t('bulkEditConfirmTitle'),
      message: t('bulkEditConfirmMessage', { count: selectedIds.length }),
      confirmLabel: t('bulkEditApply'),
      cancelLabel: t('bulkEditCancel'),
    });
    if (!ok) {
      onCancelled?.();
      return;
    }

    setError(null);
    setApplyLoading(true);
    try {
      const patches = buildPatches();
      const versions =
        preview?.expected_versions ?? (await previewBulkCards(patches, false)).expected_versions;
      const result = await applyBulkCards(patches, versions);
      setPreview(null);
      setValue('');
      onApplied(result.applied_card_ids.length);
      onClose();
    } catch {
      setError(t('bulkEditApplyError'));
    } finally {
      setApplyLoading(false);
    }
  };

  const handleClose = () => {
    setPreview(null);
    setError(null);
    onClose();
  };

  const isPriceValid =
    field !== 'price' ||
    (value.trim() !== '' && Number.isFinite(Number(value.trim())) && Number(value.trim()) > 0);
  const canPreview = value.trim().length > 0 && isPriceValid && selectedIds.length > 0;
  const loading = previewLoading || applyLoading;

  return (
    <>
      <Modal
        opened={opened}
        onClose={handleClose}
        title={t('bulkEditTitle', { count: selectedIds.length })}
        size="md"
        centered
      >
        <Stack gap="md">
          <Select
            label={t('bulkEditFieldLabel')}
            data={editableFields}
            value={field}
            onChange={(next) => {
              if (next === 'price' || next === 'title' || next === 'description') {
                setField(next);
                setValue('');
                setPreview(null);
              }
            }}
          />

          {field === 'price' ? (
            <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
              <TextInput
                label={t('bulkEditFieldPrice')}
                placeholder="100"
                inputMode="decimal"
                value={value}
                onChange={(event) => {
                  setValue(event.currentTarget.value);
                  setPreview(null);
                }}
              />
              <Select
                label={t('bulkEditFieldCurrency')}
                data={CURRENCY_OPTIONS}
                value={currency}
                onChange={(next) => {
                  if (next) {
                    setCurrency(next);
                    setPreview(null);
                  }
                }}
              />
            </SimpleGrid>
          ) : (
            <TextInput
              label={t('bulkEditValueLabel')}
              value={value}
              onChange={(event) => {
                setValue(event.currentTarget.value);
                setPreview(null);
              }}
            />
          )}

          {error ? <StatusBanner message={error} onDismiss={() => setError(null)} /> : null}

          {preview ? (
            <Stack gap="xs">
              <Text size="sm" fw={600}>
                {t('bulkEditPreviewHeading')}
              </Text>
              <div
                style={{
                  maxHeight: 260,
                  overflowY: 'auto',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 8,
                }}
              >
                {preview.items.map((item) => {
                  const editedFields =
                    field === 'price' ? new Set(['price', 'currency']) : new Set([field]);
                  const relevantIssues = item.preflight.issues.filter(
                    (issue) => issue.field !== null && editedFields.has(issue.field),
                  );
                  const hasRelevantError = relevantIssues.some(
                    (issue) => issue.severity === 'error',
                  );
                  const hasRelevantWarning = relevantIssues.length > 0 && !hasRelevantError;
                  const displayTitle = cardTitles[item.card_id] || `${item.card_id.slice(0, 8)}…`;
                  return (
                    <div
                      key={item.card_id}
                      style={{
                        flexShrink: 0,
                        padding: '10px 12px',
                        borderRadius: 'var(--radius-sm, 8px)',
                        border: '1px solid var(--line, rgba(255,255,255,0.12))',
                        background: 'var(--panel-2, rgba(255,255,255,0.02))',
                      }}
                    >
                      <Group justify="space-between" mb={6} wrap="nowrap" gap="xs">
                        <TruncatedText size="xs" fw={600} style={{ minWidth: 0 }}>
                          {displayTitle}
                        </TruncatedText>
                        {hasRelevantError ? (
                          <Badge size="xs" variant="light" color="red" style={{ flexShrink: 0 }}>
                            error
                          </Badge>
                        ) : hasRelevantWarning ? (
                          <Badge size="xs" variant="light" color="yellow" style={{ flexShrink: 0 }}>
                            warning
                          </Badge>
                        ) : null}
                      </Group>
                      {item.diffs.length === 0 ? (
                        <Text size="xs" c="dimmed">
                          {t('bulkEditNoChanges')}
                        </Text>
                      ) : (
                        <Stack gap={6}>
                          {item.diffs.map((d) => (
                            <Stack key={d.field} gap={2}>
                              <Text size="xs" c="dimmed" fw={500}>
                                {fieldLabels[d.field] ?? d.field}
                              </Text>
                              <Text size="xs" c="dimmed" style={{ opacity: 0.65 }}>
                                {String(d.before ?? '—')}
                              </Text>
                              <Text size="xs" fw={500}>
                                {String(d.after ?? '—')}
                              </Text>
                            </Stack>
                          ))}
                        </Stack>
                      )}
                      {relevantIssues.length > 0 ? (
                        <Stack gap={2} mt={6}>
                          {relevantIssues.map((issue) => (
                            <Text
                              key={`${issue.code}-${issue.field ?? ''}`}
                              size="xs"
                              c={issue.severity === 'error' ? 'red' : 'yellow'}
                            >
                              • {issue.message}
                            </Text>
                          ))}
                        </Stack>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            </Stack>
          ) : null}

          <Group justify="flex-end" gap="xs" wrap="wrap">
            <Button variant="subtle" color="gray" onClick={handleClose} disabled={loading}>
              {t('bulkEditClose')}
            </Button>
            <Button
              variant="default"
              onClick={() => void handlePreview()}
              loading={previewLoading}
              disabled={!canPreview || applyLoading}
            >
              {t('bulkEditPreview')}
            </Button>
            <Button
              onClick={() => void handleApply()}
              loading={applyLoading}
              disabled={!canPreview || previewLoading}
            >
              {t('bulkEditApply')}
            </Button>
          </Group>
        </Stack>
      </Modal>
      {dialog}
    </>
  );
}
