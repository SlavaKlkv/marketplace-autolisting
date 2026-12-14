import { useMemo, useState } from 'react';
import {
  Alert,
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

interface BulkEditModalProps {
  opened: boolean;
  selectedIds: string[];
  onClose: () => void;
  onApplied: () => void;
}

export function BulkEditModal({ opened, selectedIds, onClose, onApplied }: BulkEditModalProps) {
  const { t } = useTranslation();
  const [field, setField] = useState<string>('currency');
  const [value, setValue] = useState<string>('');
  const [preview, setPreview] = useState<BulkPreviewResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { confirm, dialog } = useConfirmDialog();

  const editableFields = useMemo(
    () => [
      { value: 'currency', label: t('bulkEditFieldCurrency') },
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
    for (const id of selectedIds) {
      patches[id] = { [field]: value.trim() };
    }
    return patches;
  };

  const handlePreview = async () => {
    setError(null);
    setLoading(true);
    try {
      const result = await previewBulkCards(buildPatches(), false);
      setPreview(result);
    } catch {
      setError(t('bulkEditPreviewError'));
    } finally {
      setLoading(false);
    }
  };

  const handleApply = async () => {
    if (!preview) return;
    const ok = await confirm({
      title: t('bulkEditConfirmTitle'),
      message: t('bulkEditConfirmMessage', { count: selectedIds.length }),
      confirmLabel: t('bulkEditApply'),
      cancelLabel: t('bulkEditCancel'),
    });
    if (!ok) return;

    setError(null);
    setLoading(true);
    try {
      await applyBulkCards(buildPatches(), preview.expected_versions);
      setPreview(null);
      setValue('');
      onApplied();
      onClose();
    } catch {
      setError(t('bulkEditApplyError'));
    } finally {
      setLoading(false);
    }
  };

  const handleClose = () => {
    setPreview(null);
    setError(null);
    onClose();
  };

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
          <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
            <Select
              label={t('bulkEditFieldLabel')}
              data={editableFields}
              value={field}
              onChange={(next) => {
                if (next) {
                  setField(next);
                  setPreview(null);
                }
              }}
            />
            <TextInput
              label={t('bulkEditValueLabel')}
              placeholder={t('bulkEditValuePlaceholder')}
              value={value}
              onChange={(event) => {
                setValue(event.currentTarget.value);
                setPreview(null);
              }}
            />
          </SimpleGrid>

          {error ? (
            <StatusBanner tone="error" message={error} onDismiss={() => setError(null)} />
          ) : null}

          {preview ? (
            <Stack gap="xs" mah={260} style={{ overflowY: 'auto' }}>
              <Text size="sm" fw={600}>
                {t('bulkEditPreviewHeading')}
              </Text>
              {preview.items.map((item) => (
                <Alert
                  key={item.card_id}
                  color={
                    item.preflight.status === 'error'
                      ? 'red'
                      : item.preflight.status === 'warning'
                        ? 'yellow'
                        : 'teal'
                  }
                  variant="light"
                >
                  <Group justify="space-between" mb={4} wrap="nowrap">
                    <Text size="xs" fw={600} truncate>
                      {item.card_id.slice(0, 8)}…
                    </Text>
                    <Badge
                      size="xs"
                      variant="light"
                      color={
                        item.preflight.status === 'error'
                          ? 'red'
                          : item.preflight.status === 'warning'
                            ? 'yellow'
                            : 'teal'
                      }
                    >
                      {item.preflight.status}
                    </Badge>
                  </Group>
                  {item.diffs.length === 0 ? (
                    <Text size="xs" c="dimmed">
                      {t('bulkEditNoChanges')}
                    </Text>
                  ) : (
                    item.diffs.map((d) => (
                      <Text key={d.field} size="xs">
                        {fieldLabels[d.field] ?? d.field}: {String(d.before ?? '—')} →{' '}
                        {String(d.after ?? '—')}
                      </Text>
                    ))
                  )}
                </Alert>
              ))}
            </Stack>
          ) : null}

          <Group justify="flex-end" gap="xs" wrap="wrap">
            <Button variant="subtle" color="gray" onClick={handleClose} disabled={loading}>
              {t('bulkEditClose')}
            </Button>
            <Button
              variant="default"
              onClick={() => void handlePreview()}
              loading={loading}
              disabled={!value.trim() || selectedIds.length === 0}
            >
              {t('bulkEditPreview')}
            </Button>
            <Button
              onClick={() => void handleApply()}
              loading={loading}
              disabled={!preview || preview.has_blocking_errors}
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
