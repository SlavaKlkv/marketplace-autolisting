import { fireEvent, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../../test-utils';
import { CardMarketplacePanel } from './CardMarketplacePanel';

const marketplaceStatus = {
  provider: 'woocommerce',
  store_url: 'http://localhost:8081',
  admin_url: 'http://localhost:8081/wp-admin/',
  currency: 'RUB',
  credentials: true,
  connected: true,
};

const publication = {
  card_id: 'card-1',
  title: 'Локал',
  status: 'PUBLISHED' as const,
  confirmed_via_readback: true,
  listing_id: '42',
  listing_url: 'http://localhost:8081/product/lokal/',
  admin_url: 'http://localhost:8081/wp-admin/post.php?post=42&action=edit',
  sku: 'SKU-1',
  marketplace_id: 'WOOCOMMERCE',
  error_code: null,
  error_message: null,
  issues: [],
  warnings: [],
  updated_at: null,
};

function renderPanel(overrides: Partial<Parameters<typeof CardMarketplacePanel>[0]> = {}) {
  return renderWithProviders(
    <CardMarketplacePanel
      isApproved
      busy={false}
      marketplaceStatus={marketplaceStatus}
      marketplacePublication={publication}
      marketplaceReadiness={null}
      onCheckMarketplaceReadiness={vi.fn()}
      onPublishToMarketplace={vi.fn()}
      onRefreshMarketplacePublication={vi.fn()}
      {...overrides}
    />,
  );
}

describe('CardMarketplacePanel', () => {
  it('показывает спиннер только у запрошенной проверки готовности', () => {
    const onPublishToMarketplace = vi.fn();
    renderPanel({ checkingMarketplaceReadiness: true, onPublishToMarketplace });

    const readiness = screen.getByRole('button', { name: 'Проверить готовность' });
    const publish = screen.getByRole('button', { name: 'Опубликовать в магазин' });
    const refresh = screen.getByRole('button', { name: 'Проверить статус' });

    expect(readiness).toHaveAttribute('data-loading', 'true');
    expect(publish).not.toHaveAttribute('data-loading', 'true');
    expect(refresh).not.toHaveAttribute('data-loading', 'true');
    expect(publish).toBeDisabled();
    expect(refresh).toBeDisabled();
  });

  it('показывает спиннер только у публикации и блокирует остальные операции', () => {
    renderPanel({ publishingToMarketplace: true });

    const readiness = screen.getByRole('button', { name: 'Проверить готовность' });
    const publish = screen.getByRole('button', { name: 'Опубликовать в магазин' });
    const refresh = screen.getByRole('button', { name: 'Проверить статус' });

    expect(publish).toHaveAttribute('data-loading', 'true');
    expect(readiness).not.toHaveAttribute('data-loading', 'true');
    expect(refresh).not.toHaveAttribute('data-loading', 'true');
    expect(readiness).toBeDisabled();
    expect(refresh).toBeDisabled();
  });

  it('показывает спиннер только у проверки статуса и блокирует остальные операции', () => {
    renderPanel({ refreshingMarketplacePublication: true });

    const readiness = screen.getByRole('button', { name: 'Проверить готовность' });
    const publish = screen.getByRole('button', { name: 'Опубликовать в магазин' });
    const refresh = screen.getByRole('button', { name: 'Проверить статус' });

    expect(refresh).toHaveAttribute('data-loading', 'true');
    expect(readiness).not.toHaveAttribute('data-loading', 'true');
    expect(publish).not.toHaveAttribute('data-loading', 'true');
    expect(readiness).toBeDisabled();
    expect(publish).toBeDisabled();
  });

  it('без активных операций кнопки доступны и без спиннеров', () => {
    const onPublishToMarketplace = vi.fn();
    renderPanel({ onPublishToMarketplace });

    const buttons = [
      screen.getByRole('button', { name: 'Проверить готовность' }),
      screen.getByRole('button', { name: 'Опубликовать в магазин' }),
      screen.getByRole('button', { name: 'Проверить статус' }),
    ];
    for (const button of buttons) {
      expect(button).toBeEnabled();
      expect(button).not.toHaveAttribute('data-loading', 'true');
    }

    fireEvent.click(screen.getByRole('button', { name: 'Опубликовать в магазин' }));
    expect(onPublishToMarketplace).toHaveBeenCalledOnce();
  });
});
