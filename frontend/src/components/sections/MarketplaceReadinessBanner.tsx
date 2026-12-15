import { Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { MarketplaceReadinessIssue, MarketplaceReadinessReport } from '../../api/marketplace';
import { readinessBannerTone, readinessIssueHint } from '../../utils/marketplaceReadiness';
import { STATUS_BANNER_SHORT_MS, StatusBanner } from '../StatusBanner';

interface MarketplaceReadinessBannerProps {
  report: MarketplaceReadinessReport;
}

/** Одна строка замечания: человекочитаемый текст + подсказка, код — вторичный. */
export function MarketplaceReadinessIssueRow({ issue }: { issue: MarketplaceReadinessIssue }) {
  const { t } = useTranslation();
  const hint = readinessIssueHint(issue.code, t);
  const isBlocking = issue.severity === 'BLOCKING';

  return (
    <div className="mp-readiness-issue" data-severity={issue.severity}>
      <div className="mp-readiness-issue-main">
        <Text size="sm" fw={isBlocking ? 500 : 400} className="mp-readiness-issue-message">
          {issue.message}
        </Text>
        {hint ? (
          <Text size="xs" c="dimmed" className="mp-readiness-issue-hint">
            {hint}
          </Text>
        ) : null}
      </div>
      <code className="mp-readiness-issue-code" title={issue.code}>
        {issue.code}
      </code>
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
 * Блокирующие замечания остаются на экране; успех скрывается сам.
 */
export function MarketplaceReadinessBanner({ report }: MarketplaceReadinessBannerProps) {
  const { t } = useTranslation();
  const tone = readinessBannerTone(report.ready, report.issues);
  const blocked = !report.ready;

  return (
    <StatusBanner
      tone={tone}
      title={blocked ? t('marketReadinessBlocked') : t('marketReadinessReady')}
      durationMs={blocked ? null : STATUS_BANNER_SHORT_MS}
      resetKey={`${report.ready}-${report.issues.map((i) => i.code).join('|')}`}
    >
      <MarketplaceReadinessIssueList issues={report.issues} />
    </StatusBanner>
  );
}
