import type { TFunction } from 'i18next';

import type { MarketplaceReadinessIssue } from '../api/marketplace';
import type { StatusBannerTone } from '../components/StatusBanner';

/** Известные коды marketplace-readiness → ключ i18n-подсказки, что сделать пользователю. */
const ISSUE_HINT_KEYS: Record<string, string> = {
  FINGERPRINT_MISSING: 'marketIssueHintFingerprintMissing',
  FINGERPRINT_CONFLICT: 'marketIssueHintFingerprintConflict',
  PRICE_NOT_CONFIRMED: 'marketIssueHintPriceNotConfirmed',
  PRICE_MISSING: 'marketIssueHintPriceMissing',
  PRICE_INVALID: 'marketIssueHintPriceInvalid',
  CURRENCY_MISMATCH: 'marketIssueHintCurrencyMismatch',
  CURRENCY_INVALID: 'marketIssueHintCurrencyInvalid',
  CURRENCY_UNSUPPORTED: 'marketIssueHintCurrencyUnsupported',
  TITLE_MISSING: 'marketIssueHintTitleMissing',
  TITLE_TOO_LONG: 'marketIssueHintTitleTooLong',
  SKU_INVALID: 'marketIssueHintSkuInvalid',
  DESCRIPTION_MISSING: 'marketIssueHintDescriptionMissing',
  IMAGES_MISSING: 'marketIssueHintImagesMissing',
  QUANTITY_INVALID: 'marketIssueHintQuantityInvalid',
  VERSION_CONFLICT: 'marketIssueHintVersionConflict',
};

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

/** Подсказка «что сделать» по коду замечания; неизвестные коды — без подсказки. */
export function readinessIssueHint(code: string, t: TFunction): string | null {
  const key = ISSUE_HINT_KEYS[code];
  if (!key) {
    return null;
  }
  const hint = t(key);
  return hint && hint !== key ? hint : null;
}
