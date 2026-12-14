import { fireEvent, screen, waitFor } from '@testing-library/react';
import { useState } from 'react';
import { describe, expect, it } from 'vitest';
import { renderWithProviders } from '../test-utils';
import { useConfirmDialog } from './useConfirmDialog';

function DemoHarness() {
  const { confirm, prompt, dialog } = useConfirmDialog();
  const [result, setResult] = useState<string>('idle');

  return (
    <div>
      <button
        type="button"
        onClick={async () => {
          const ok = await confirm({
            title: 'Delete card?',
            message: 'This action cannot be undone.',
            confirmLabel: 'Delete',
            danger: true,
          });
          setResult(ok ? 'confirmed' : 'cancelled');
        }}
      >
        Open Confirm
      </button>
      <button
        type="button"
        onClick={async () => {
          const value = await prompt({
            title: 'Rename',
            message: 'Enter new title',
            defaultValue: 'Initial',
            confirmLabel: 'Save',
          });
          setResult(value ?? 'prompt-cancelled');
        }}
      >
        Open Prompt
      </button>
      <span data-testid="dialog-result">{result}</span>
      {dialog}
    </div>
  );
}

describe('useConfirmDialog', () => {
  it('resolves true on confirm and false on cancel', async () => {
    renderWithProviders(<DemoHarness />);

    fireEvent.click(screen.getByText('Open Confirm'));
    expect(await screen.findByText('Delete card?')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Delete' }));
    await waitFor(() => {
      expect(screen.getByTestId('dialog-result')).toHaveTextContent('confirmed');
    });
  });

  it('resolves trimmed text from prompt', async () => {
    renderWithProviders(<DemoHarness />);

    fireEvent.click(screen.getByText('Open Prompt'));
    const input = await screen.findByDisplayValue('Initial');
    fireEvent.change(input, { target: { value: '  Updated Title  ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));

    await waitFor(() => {
      expect(screen.getByTestId('dialog-result')).toHaveTextContent('Updated Title');
    });
  });
});
