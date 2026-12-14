import { fireEvent, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import * as hardeningApi from '../../api/hardening';
import { renderWithProviders } from '../../test-utils';
import { BulkEditModal } from './BulkEditModal';

describe('BulkEditModal', () => {
  it('runs preview -> diff -> confirm dialog -> apply flow', async () => {
    const previewSpy = vi.spyOn(hardeningApi, 'previewBulkCards').mockResolvedValue({
      items: [
        {
          card_id: '11111111-1111-1111-1111-111111111111',
          current_etag: 'v1:abcdef',
          diffs: [{ field: 'currency', before: 'EUR', after: 'USD' }],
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
        onClose={onClose}
        onApplied={onApplied}
      />,
    );

    const input = await screen.findByPlaceholderText('Например, USD');
    fireEvent.change(input, { target: { value: 'USD' } });
    fireEvent.click(screen.getByRole('button', { name: 'Предпросмотр (Diff)' }));

    expect(await screen.findByText(/currency: EUR → USD/)).toBeInTheDocument();
    expect(previewSpy).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole('button', { name: 'Применить' }));
    expect(await screen.findByText('Применить массовые изменения?')).toBeInTheDocument();

    const confirmButtons = screen.getAllByRole('button', { name: 'Применить' });
    fireEvent.click(confirmButtons[confirmButtons.length - 1]);

    await waitFor(() => {
      expect(applySpy).toHaveBeenCalledTimes(1);
      expect(onApplied).toHaveBeenCalledTimes(1);
    });
  });
});
