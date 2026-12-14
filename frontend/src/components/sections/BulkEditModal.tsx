import { useState } from 'react';
import { Alert, Badge, Button, Group, Modal, Select, Stack, Text, TextInput } from '@mantine/core';

import { applyBulkCards, previewBulkCards, type BulkPreviewResult } from '../../api/hardening';
import { useConfirmDialog } from '../../hooks/useConfirmDialog';

const EDITABLE_FIELDS = [
  { value: 'currency', label: 'Валюта (currency)' },
  { value: 'price', label: 'Цена (price)' },
  { value: 'title', label: 'Заголовок (title)' },
  { value: 'description', label: 'Описание (description)' },
];

interface BulkEditModalProps {
  opened: boolean;
  selectedIds: string[];
  onClose: () => void;
  onApplied: () => void;
}

export function BulkEditModal({ opened, selectedIds, onClose, onApplied }: BulkEditModalProps) {
  const [field, setField] = useState<string>('currency');
  const [value, setValue] = useState<string>('');
  const [preview, setPreview] = useState<BulkPreviewResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { confirm, dialog } = useConfirmDialog();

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
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось построить предпросмотр.');
    } finally {
      setLoading(false);
    }
  };

  const handleApply = async () => {
    if (!preview) return;
    const ok = await confirm({
      title: 'Применить массовые изменения?',
      message: `Будет обновлено карточек: ${selectedIds.length}. При конфликте версий изменения будут отклонены.`,
      confirmLabel: 'Применить',
      cancelLabel: 'Отмена',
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
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось применить изменения.');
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
        title={`Массовое редактирование (${selectedIds.length})`}
        size="lg"
        centered
      >
        <Stack gap="md">
          <Group grow align="flex-end">
            <Select
              label="Поле"
              data={EDITABLE_FIELDS}
              value={field}
              onChange={(next) => {
                if (next) {
                  setField(next);
                  setPreview(null);
                }
              }}
            />
            <TextInput
              label="Новое значение"
              placeholder="Например, USD"
              value={value}
              onChange={(event) => {
                setValue(event.currentTarget.value);
                setPreview(null);
              }}
            />
          </Group>

          {error ? <Alert color="red">{error}</Alert> : null}

          {preview ? (
            <Stack gap="xs">
              <Text size="sm" fw={600}>
                Предпросмотр изменений (Diff + Pre-flight):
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
                  <Group justify="space-between" mb={4}>
                    <Text size="xs" fw={600}>
                      {item.card_id.slice(0, 8)}… ({item.current_etag})
                    </Text>
                    <Badge
                      size="xs"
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
                      Без изменений
                    </Text>
                  ) : (
                    item.diffs.map((d) => (
                      <Text key={d.field} size="xs">
                        {d.field}: {String(d.before ?? '—')} → {String(d.after ?? '—')}
                      </Text>
                    ))
                  )}
                </Alert>
              ))}
            </Stack>
          ) : null}

          <Group justify="flex-end" gap="sm">
            <Button variant="default" onClick={handleClose} disabled={loading}>
              Закрыть
            </Button>
            <Button
              variant="light"
              onClick={() => void handlePreview()}
              loading={loading}
              disabled={!value.trim() || selectedIds.length === 0}
            >
              Предпросмотр (Diff)
            </Button>
            <Button
              onClick={() => void handleApply()}
              loading={loading}
              disabled={!preview || preview.has_blocking_errors}
            >
              Применить
            </Button>
          </Group>
        </Stack>
      </Modal>
      {dialog}
    </>
  );
}
