import { fireEvent, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import * as hardeningApi from '../../api/hardening';
import { renderWithProviders } from '../../test-utils';
import { BulkEditModal } from './BulkEditModal';

describe('BulkEditModal', () => {
  it('runs price + currency preview -> stacked diff -> confirm dialog -> apply flow', async () => {
    const previewSpy = vi.spyOn(hardeningApi, 'previewBulkCards').mockResolvedValue({
      items: [
        {
          card_id: '11111111-1111-1111-1111-111111111111',
          current_etag: 'v1:abcdef',
          diffs: [
            { field: 'price', before: '50', after: '100' },
            { field: 'currency', before: 'EUR', after: 'USD' },
          ],
          preflight: { status: 'ok', issues: [] },
        },
      ],
      expected_versions: { '11111111-1111-1111-1111-111111111111': 'v1:abcdef' },
      has_blocking_errors: false,
    });
    const applySpy = vi.spyOn(hardeningApi, 'applyBulkCards').mockResolvedValue({
      applied_card_ids: ['11111111-1111-1111-1111-111111111111'],
    });
    const onApplied = vi.fn();
    const onClose = vi.fn();

    renderWithProviders(
      <BulkEditModal
        opened
        selectedIds={['11111111-1111-1111-1111-111111111111']}
        cardTitles={{ '11111111-1111-1111-1111-111111111111': 'Desk Lamp' }}
        onClose={onClose}
        onApplied={onApplied}
      />,
    );

    const input = await screen.findByPlaceholderText('100');
    fireEvent.change(input, { target: { value: '100' } });
    fireEvent.click(screen.getByRole('button', { name: 'Предпросмотр' }));

    expect(await screen.findByText('Desk Lamp')).toBeInTheDocument();
    expect(screen.getByText('50')).toBeInTheDocument();
    expect(screen.getByText('100')).toBeInTheDocument();
    expect(previewSpy).toHaveBeenCalledWith(
      { '11111111-1111-1111-1111-111111111111': { price: '100', currency: 'USD' } },
      false,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Применить' }));
    expect(await screen.findByText('Применить массовые изменения?')).toBeInTheDocument();

    const confirmButtons = screen.getAllByRole('button', { name: 'Применить' });
    fireEvent.click(confirmButtons[confirmButtons.length - 1]);

    await waitFor(() => {
      expect(applySpy).toHaveBeenCalledTimes(1);
      expect(onApplied).toHaveBeenCalledTimes(1);
    });
  });

  it('показывает спиннер только у той кнопки, действие которой выполняется', async () => {
    let resolvePreview: (value: hardeningApi.BulkPreviewResult) => void = () => {};
    vi.spyOn(hardeningApi, 'previewBulkCards').mockImplementation(
      () =>
        new Promise((resolve) => {
          resolvePreview = resolve;
        }),
    );
    const onClose = vi.fn();
    const onApplied = vi.fn();

    renderWithProviders(
      <BulkEditModal
        opened
        selectedIds={['11111111-1111-1111-1111-111111111111']}
        cardTitles={{ '11111111-1111-1111-1111-111111111111': 'Desk Lamp' }}
        onClose={onClose}
        onApplied={onApplied}
      />,
    );

    fireEvent.change(await screen.findByPlaceholderText('100'), { target: { value: '100' } });
    const previewBtn = screen.getByRole('button', { name: 'Предпросмотр' });
    const applyBtn = screen.getByRole('button', { name: 'Применить' });

    fireEvent.click(previewBtn);

    expect(previewBtn).toHaveAttribute('data-loading', 'true');
    expect(applyBtn).not.toHaveAttribute('data-loading', 'true');
    expect(applyBtn).toBeDisabled();

    resolvePreview({
      items: [],
      expected_versions: { '11111111-1111-1111-1111-111111111111': 'v1:abcdef' },
      has_blocking_errors: false,
    });
    await waitFor(() => expect(previewBtn).not.toHaveAttribute('data-loading', 'true'));
  });
});
