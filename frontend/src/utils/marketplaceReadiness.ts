import type { MarketplaceReadinessIssue } from '../api/marketplace';
import type { StatusBannerTone } from '../components/StatusBanner';

/**
 * Коды, которые уже покрыты блоком «Готовность к публикации» /
 * текстом «Сначала одобрите карточку» — в баннере магазина не дублируем.
 */
const CARD_LEVEL_DUPLICATE_CODES = new Set([
  'FINGERPRINT_MISSING',
  'FINGERPRINT_CONFLICT',
  'PRICE_MISSING',
  'TITLE_MISSING',
  'TITLE_TOO_LONG',
  'DESCRIPTION_MISSING',
  'IMAGES_MISSING',
]);

/** Тон баннера: блокирующие замечания — error, только warnings — warning, иначе success. */
export function readinessBannerTone(
  ready: boolean,
  issues: readonly MarketplaceReadinessIssue[],
): StatusBannerTone {
  if (ready) {
    return 'success';
  }
  if (issues.some((issue) => issue.severity === 'BLOCKING')) {
    return 'error';
  }
  return 'warning';
}

/** Замечания, которых нет в общей готовности карточки (валюта магазина, SKU и т.п.). */
export function marketplaceUniqueIssues(
  issues: readonly MarketplaceReadinessIssue[],
): MarketplaceReadinessIssue[] {
  return issues.filter((issue) => !CARD_LEVEL_DUPLICATE_CODES.has(issue.code));
}
