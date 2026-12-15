import { describe, expect, it } from 'vitest';

import type { MarketplaceReadinessIssue } from '../api/marketplace';

import { marketplaceUniqueIssues, readinessBannerTone } from './marketplaceReadiness';

describe('marketplaceReadiness helpers', () => {
  it('выбирает tone по ready и severity', () => {
    const blocking: MarketplaceReadinessIssue = {
      code: 'PRICE_NOT_CONFIRMED',
      severity: 'BLOCKING',
      message: 'Цена продажи должна быть подтверждена.',
      field: 'price',
    };
    const warning: MarketplaceReadinessIssue = {
      code: 'IMAGES_MISSING',
      severity: 'WARNING',
      message: 'Нет фотографий товара.',
      field: 'image_urls',
    };

    expect(readinessBannerTone(true, [])).toBe('success');
    expect(readinessBannerTone(false, [blocking])).toBe('error');
    expect(readinessBannerTone(false, [warning])).toBe('warning');
    expect(readinessBannerTone(false, [warning, blocking])).toBe('error');
  });

  it('отфильтровывает дубли общей готовности карточки', () => {
    const issues: MarketplaceReadinessIssue[] = [
      {
        code: 'FINGERPRINT_MISSING',
        severity: 'BLOCKING',
        message: 'Карточка ещё не одобрена.',
        field: 'approved_fingerprint',
      },
      {
        code: 'CURRENCY_MISMATCH',
        severity: 'BLOCKING',
        message: 'Валюта не совпадает.',
        field: 'currency',
      },
      {
        code: 'SKU_INVALID',
        severity: 'BLOCKING',
        message: 'SKU некорректен.',
        field: 'sku',
      },
    ];

    expect(marketplaceUniqueIssues(issues).map((i) => i.code)).toEqual([
      'CURRENCY_MISMATCH',
      'SKU_INVALID',
    ]);
  });
});
