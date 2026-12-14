import type { AdminStageRun } from '../../../api/client';

export const STAGES_PER_PAGE = 10;
export const ISSUES_PER_PAGE = 10;
export const EVIDENCE_PER_PAGE = 10;
export const PRICES_PER_PAGE = 10;
export const PAGES_PER_PAGE = 10;
export const BLOCKS_PER_PAGE = 10;

export function hasRestartableFailedStages(stages: AdminStageRun[]): boolean {
  const latestByKey = new Map<string, AdminStageRun>();
  for (const stage of stages) {
    const key = `${stage.stage_name}:${stage.source_document_id ?? ''}:${stage.page_id ?? ''}`;
    const existing = latestByKey.get(key);
    if (!existing || stage.attempt > existing.attempt) {
      latestByKey.set(key, stage);
    }
  }
  for (const stage of latestByKey.values()) {
    if (stage.status.toUpperCase() === 'FAILED') {
      return true;
    }
  }
  return false;
}

export function formatRatioPercent(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === '') {
    return '';
  }
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) {
    return '';
  }
  return ` (${Math.round(numeric * 100)}%)`;
}

export function formatModelCost(
  costAmount: string | null,
  currencyCode: string,
  estimated: boolean,
): string | null {
  if (!costAmount) {
    return null;
  }
  const numeric = Number(costAmount);
  const formatted = Number.isFinite(numeric)
    ? numeric >= 0.01
      ? numeric.toFixed(4)
      : numeric.toFixed(6).replace(/0+$/, '').replace(/\.$/, '')
    : costAmount;
  const prefix = estimated ? '~' : '';
  if (currencyCode.toUpperCase() === 'USD') {
    return `${prefix}$${formatted}`;
  }
  return `${prefix}${formatted} ${currencyCode}`;
}
