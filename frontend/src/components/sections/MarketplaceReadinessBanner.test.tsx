import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import type { MarketplaceReadinessReport } from '../../api/marketplace';
import { renderWithProviders } from '../../test-utils';
import { MarketplaceReadinessBanner } from './MarketplaceReadinessBanner';

const blockedReport: MarketplaceReadinessReport = {
  ready: false,
  computed_fingerprint: null,
  checked_remote: false,
  issues: [
    {
      code: 'FINGERPRINT_MISSING',
      severity: 'BLOCKING',
      message: 'Нет согласованного fingerprint карточки.',
      field: 'approved_fingerprint',
    },
    {
      code: 'PRICE_NOT_CONFIRMED',
      severity: 'BLOCKING',
      message: 'Цена продажи должна быть подтверждена.',
      field: 'price',
    },
    {
      code: 'CURRENCY_MISMATCH',
      severity: 'BLOCKING',
      message: 'Валюта карточки USD не совпадает с валютой магазина RUB.',
      field: 'currency',
    },
  ],
};

describe('MarketplaceReadinessBanner', () => {
  it('показывает заголовок, тексты замечаний, подсказки и коды без сырого [CODE]', () => {
    renderWithProviders(<MarketplaceReadinessBanner report={blockedReport} />);

    const banner = screen.getByRole('alert');
    expect(banner).toHaveAttribute('data-tone', 'error');
    expect(banner).toHaveTextContent('Перед публикацией нужно устранить замечания');
    expect(banner).toHaveTextContent('Нет согласованного fingerprint карточки.');
    expect(banner).toHaveTextContent('Цена продажи должна быть подтверждена.');
    expect(banner).toHaveTextContent('Валюта карточки USD не совпадает с валютой магазина RUB.');
    expect(banner).toHaveTextContent('Одобрите карточку');
    expect(banner).toHaveTextContent('подтвердите');
    expect(banner).toHaveTextContent('FINGERPRINT_MISSING');
    expect(banner).toHaveTextContent('PRICE_NOT_CONFIRMED');
    expect(banner).toHaveTextContent('CURRENCY_MISMATCH');
    expect(banner.textContent).not.toMatch(/\[FINGERPRINT_MISSING\]/);
  });

  it('для ready показывает success без списка замечаний', () => {
    renderWithProviders(
      <MarketplaceReadinessBanner
        report={{
          ready: true,
          issues: [],
          computed_fingerprint: 'abc',
          checked_remote: true,
        }}
      />,
    );

    const banner = screen.getByRole('status');
    expect(banner).toHaveAttribute('data-tone', 'success');
    expect(banner).toHaveTextContent('Карточка готова к публикации в магазин');
    expect(banner.querySelector('.mp-readiness-issue')).toBeNull();
  });
});
