import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import type { MarketplaceReadinessReport } from '../../api/marketplace';
import { renderWithProviders } from '../../test-utils';
import { MarketplaceReadinessBanner } from './MarketplaceReadinessBanner';

const blockedDuplicatesOnly: MarketplaceReadinessReport = {
  ready: false,
  computed_fingerprint: null,
  checked_remote: false,
  issues: [
    {
      code: 'FINGERPRINT_MISSING',
      severity: 'BLOCKING',
      message: 'Карточка ещё не одобрена.',
      field: 'approved_fingerprint',
    },
    {
      code: 'PRICE_MISSING',
      severity: 'BLOCKING',
      message: 'Не задана цена продажи.',
      field: 'price',
    },
  ],
};

const blockedWithUnique: MarketplaceReadinessReport = {
  ready: false,
  computed_fingerprint: null,
  checked_remote: false,
  issues: [
    {
      code: 'FINGERPRINT_MISSING',
      severity: 'BLOCKING',
      message: 'Карточка ещё не одобрена.',
      field: 'approved_fingerprint',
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
  it('при дублях общей готовности — короткий текст без кодов и списка', () => {
    renderWithProviders(<MarketplaceReadinessBanner report={blockedDuplicatesOnly} />);

    const banner = screen.getByRole('status');
    expect(banner).toHaveAttribute('data-tone', 'warning');
    expect(banner).toHaveTextContent('См. замечания в блоке «Готовность к публикации» выше.');
    expect(banner).not.toHaveTextContent('Перед публикацией нужно устранить замечания');
    expect(banner).not.toHaveTextContent('fingerprint');
    expect(banner).not.toHaveTextContent('FINGERPRINT_MISSING');
    expect(banner).not.toHaveTextContent('PRICE_MISSING');
    expect(banner).not.toHaveTextContent('Не задана цена продажи.');
    expect(banner.querySelector('.mp-readiness-issue')).toBeNull();
  });

  it('показывает только marketplace-уникальные замечания без кодов', () => {
    renderWithProviders(<MarketplaceReadinessBanner report={blockedWithUnique} />);

    const banner = screen.getByRole('alert');
    expect(banner).toHaveTextContent('Валюта карточки USD не совпадает с валютой магазина RUB.');
    expect(banner).not.toHaveTextContent('Карточка ещё не одобрена.');
    expect(banner).not.toHaveTextContent('CURRENCY_MISMATCH');
    expect(banner).not.toHaveTextContent('FINGERPRINT_MISSING');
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
