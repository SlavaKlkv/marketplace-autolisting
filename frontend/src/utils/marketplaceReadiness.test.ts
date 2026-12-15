import { describe, expect, it, vi } from 'vitest';

import type { MarketplaceReadinessIssue } from '../api/marketplace';

import { readinessBannerTone, readinessIssueHint } from './marketplaceReadiness';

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

  it('возвращает подсказку для известного кода и null для неизвестного', () => {
    const t = vi.fn((key: string) =>
      key === 'marketIssueHintFingerprintMissing'
        ? 'Одобрите карточку — так зафиксируется согласованный fingerprint.'
        : key,
    );

    expect(readinessIssueHint('FINGERPRINT_MISSING', t as never)).toContain('Одобрите');
    expect(readinessIssueHint('UNKNOWN_CODE', t as never)).toBeNull();
  });
});
