import { Button, Group, Modal, Stack, Text, TextInput } from '@mantine/core';
import { useCallback, useState, type ReactNode } from 'react';

export interface ConfirmDialogOptions {
  title: string;
  message: string;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
}

export interface PromptDialogOptions {
  title: string;
  message: string;
  defaultValue?: string;
  placeholder?: string;
  confirmLabel?: string;
  cancelLabel?: string;
}

type PendingDialog =
  | (ConfirmDialogOptions & { kind: 'confirm'; resolve: (value: boolean) => void })
  | (PromptDialogOptions & { kind: 'prompt'; resolve: (value: string | null) => void });

/** Promise-обёртка над Mantine Modal вместо нативных window.confirm / window.prompt. */
export function useConfirmDialog(): {
  confirm: (options: ConfirmDialogOptions) => Promise<boolean>;
  prompt: (options: PromptDialogOptions) => Promise<string | null>;
  dialog: ReactNode;
} {
  const [pending, setPending] = useState<PendingDialog | null>(null);
  const [promptValue, setPromptValue] = useState('');

  const confirm = useCallback((options: ConfirmDialogOptions) => {
    return new Promise<boolean>((resolve) => {
      setPending({ kind: 'confirm', ...options, resolve });
    });
  }, []);

  const prompt = useCallback((options: PromptDialogOptions) => {
    setPromptValue(options.defaultValue ?? '');
    return new Promise<string | null>((resolve) => {
      setPending({ kind: 'prompt', ...options, resolve });
    });
  }, []);

  const handleCancel = useCallback(() => {
    if (!pending) return;
    if (pending.kind === 'confirm') {
      pending.resolve(false);
    } else {
      pending.resolve(null);
    }
    setPending(null);
  }, [pending]);

  const handleConfirm = useCallback(() => {
    if (!pending) return;
    if (pending.kind === 'confirm') {
      pending.resolve(true);
    } else {
      const trimmed = promptValue.trim();
      pending.resolve(trimmed ? trimmed : null);
    }
    setPending(null);
  }, [pending, promptValue]);

  const dialog =
    pending === null ? null : (
      <Modal opened onClose={handleCancel} title={pending.title} centered>
        <Stack gap="md">
          <Text size="sm">{pending.message}</Text>
          {pending.kind === 'prompt' ? (
            <TextInput
              value={promptValue}
              onChange={(event) => setPromptValue(event.currentTarget.value)}
              placeholder={pending.placeholder}
              data-autofocus
            />
          ) : null}
          <Group justify="flex-end" gap="sm">
            <Button variant="default" onClick={handleCancel}>
              {pending.cancelLabel ?? 'Cancel'}
            </Button>
            <Button
              color={pending.kind === 'confirm' && pending.danger ? 'red' : undefined}
              onClick={handleConfirm}
            >
              {pending.confirmLabel ?? (pending.kind === 'prompt' ? 'Save' : 'Confirm')}
            </Button>
          </Group>
        </Stack>
      </Modal>
    );

  return { confirm, prompt, dialog };
}
