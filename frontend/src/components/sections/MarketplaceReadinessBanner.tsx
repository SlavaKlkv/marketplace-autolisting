import { Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { MarketplaceReadinessIssue, MarketplaceReadinessReport } from '../../api/marketplace';
import { marketplaceUniqueIssues, readinessBannerTone } from '../../utils/marketplaceReadiness';
import { STATUS_BANNER_SHORT_MS, StatusBanner, type StatusBannerTone } from '../StatusBanner';

interface MarketplaceReadinessBannerProps {
  report: MarketplaceReadinessReport;
  /** Вызывается, когда баннер скрылся (таймер или крестик) — отчёт считается показанным. */
  onDismiss?: () => void;
}

/** Одна строка замечания: только человекочитаемый текст, без кодов и дублирующих подсказок. */
export function MarketplaceReadinessIssueRow({ issue }: { issue: MarketplaceReadinessIssue }) {
  const isBlocking = issue.severity === 'BLOCKING';

  return (
    <div className="mp-readiness-issue" data-severity={issue.severity}>
      <Text size="sm" fw={isBlocking ? 500 : 400} className="mp-readiness-issue-message">
        {issue.message}
      </Text>
    </div>
  );
}

/** Список замечаний готовности / публикации с единым визуалом. */
export function MarketplaceReadinessIssueList({
  issues,
}: {
  issues: readonly MarketplaceReadinessIssue[];
}) {
  if (issues.length === 0) {
    return null;
  }
  return (
    <Stack gap={8} className="mp-readiness-issue-list">
      {issues.map((issue, idx) => (
        <MarketplaceReadinessIssueRow
          key={`${issue.code}-${issue.field ?? ''}-${idx}`}
          issue={issue}
        />
      ))}
    </Stack>
  );
}

/**
 * Баннер готовности карточки к публикации в магазин.
 * Результат проверки автоскрывается (включая блокирующие замечания магазина),
 * чтобы баннер не «залипал» на экране; красный error закрывается только вручную,
 * поэтому blocked-отчёт показываем как warning.
 * Дубли общей готовности карточки не перечисляем — только уникальное для магазина.
 */
export function MarketplaceReadinessBanner({ report, onDismiss }: MarketplaceReadinessBannerProps) {
  const { t } = useTranslation();
  const tone = readinessBannerTone(report.ready, report.issues);
  const blocked = !report.ready;
  const uniqueIssues = marketplaceUniqueIssues(report.issues);
  const duplicatesOnly = blocked && uniqueIssues.length === 0;
  const hasUniqueIssues = blocked && uniqueIssues.length > 0;
  // error не автоскрывается — blocked-отчёт с замечаниями показываем как warning.
  const bannerTone: StatusBannerTone = tone === 'error' ? 'warning' : tone;

  return (
    <StatusBanner
      tone={bannerTone}
      title={
        duplicatesOnly
          ? t('marketReadinessSeeAbove')
          : blocked
            ? t('marketReadinessBlocked')
            : t('marketReadinessReady')
      }
      durationMs={STATUS_BANNER_SHORT_MS}
      resetKey={`${report.ready}-${report.issues.map((i) => i.code).join('|')}`}
      onDismiss={onDismiss}
    >
      {hasUniqueIssues ? <MarketplaceReadinessIssueList issues={uniqueIssues} /> : null}
    </StatusBanner>
  );
}
