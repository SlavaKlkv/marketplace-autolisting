import { Badge, Group, Stack, Text, Tabs } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { AdminJobDetail, QualityReport } from '../../../api/client';
import { formatModelCost, formatRatioPercent } from './formatHelpers';

interface AdminJobOverviewTabProps {
  qualityReport: QualityReport | null;
  aiModels: NonNullable<AdminJobDetail['ai_models']>;
}

export function AdminJobOverviewTab({ qualityReport, aiModels }: AdminJobOverviewTabProps) {
  const { t } = useTranslation();

  return (
    <Tabs.Panel value="overview" pt="sm">
      <Stack gap="md">
        <div className="mp-surface-subtle" style={{ padding: '14px' }}>
          <Stack gap="xs">
            <Text fw={600} size="sm">
              {t('adminQualityCoverageHeading')}
            </Text>
            {!qualityReport ? (
              <Text size="sm" c="dimmed">
                {t('adminQualityEmpty')}
              </Text>
            ) : (
              <Stack gap="xs">
                <Group gap="xs" wrap="wrap">
                  <Badge variant="light" color="teal" size="sm">
                    {t('adminQualityPages', {
                      completed: qualityReport.metrics.coverage.pages_completed ?? 0,
                      total: qualityReport.metrics.coverage.pages_total ?? 0,
                    })}
                    {formatRatioPercent(qualityReport.metrics.coverage.pages_coverage)}
                  </Badge>
                  <Badge variant="light" color="blue" size="sm">
                    {t('adminQualityEvidence', {
                      confirmed: qualityReport.metrics.coverage.evidence_confirmed ?? 0,
                      total: qualityReport.metrics.coverage.evidence_total ?? 0,
                    })}
                    {formatRatioPercent(qualityReport.metrics.coverage.evidence_confirmed_ratio)}
                  </Badge>
                  <Badge variant="light" color="cyan" size="sm">
                    {t('adminQualityPrices', {
                      confirmed: qualityReport.metrics.coverage.prices_scope_confirmed ?? 0,
                      total: qualityReport.metrics.coverage.prices_total ?? 0,
                    })}
                    {formatRatioPercent(qualityReport.metrics.coverage.prices_scope_ratio)}
                  </Badge>
                  <Badge variant="light" color="indigo" size="sm">
                    {t('adminQualityCardsComplete', {
                      complete: qualityReport.metrics.coverage.cards_complete ?? 0,
                      total: qualityReport.metrics.cards.total ?? 0,
                    })}
                    {formatRatioPercent(qualityReport.metrics.coverage.cards_complete_ratio)}
                  </Badge>
                </Group>
                <Text size="xs" c="dimmed">
                  {t('adminQualityCardsBreakdown', {
                    approved: qualityReport.metrics.cards.approved ?? 0,
                    rejected: qualityReport.metrics.cards.rejected ?? 0,
                    pending: qualityReport.metrics.cards.pending ?? 0,
                  })}
                </Text>
                <Text size="xs" fw={500} c="dimmed">
                  {t('adminQualityConflictsHeading')}
                </Text>
                <Group gap="xs" wrap="wrap">
                  <Badge variant="outline" color="gray" size="xs">
                    {t('adminQualityOpenMatches', {
                      count: qualityReport.metrics.conflicts.open_match_candidates ?? 0,
                    })}
                  </Badge>
                  <Badge variant="outline" color="gray" size="xs">
                    {t('adminQualityRejectedEvidence', {
                      count: qualityReport.metrics.conflicts.rejected_evidence ?? 0,
                    })}
                  </Badge>
                  <Badge variant="outline" color="gray" size="xs">
                    {t('adminQualityUnconfirmedPrices', {
                      count: qualityReport.metrics.conflicts.unconfirmed_price_scope ?? 0,
                    })}
                  </Badge>
                  <Badge variant="outline" color="gray" size="xs">
                    {t('adminQualityOpenReviews', {
                      count: qualityReport.metrics.conflicts.open_field_reviews ?? 0,
                    })}
                  </Badge>
                  <Badge variant="outline" color="gray" size="xs">
                    {t('adminQualityOpenClarifications', {
                      count: qualityReport.metrics.conflicts.open_clarifications ?? 0,
                    })}
                  </Badge>
                </Group>
              </Stack>
            )}
          </Stack>
        </div>

        <div className="mp-surface-subtle" style={{ padding: '14px' }}>
          <Stack gap="xs">
            <Group justify="space-between" align="center">
              <Text fw={600} size="sm">
                {t('adminAiModelsHeading')}
              </Text>
              <Badge variant="light" color="gray" size="xs">
                {aiModels.length}
              </Badge>
            </Group>
            {aiModels.length === 0 ? (
              <Text size="sm" c="dimmed">
                {t('adminAiModelsEmpty')}
              </Text>
            ) : (
              <Stack gap="xs">
                {aiModels.map((model) => {
                  const formattedCost = model.is_paid
                    ? formatModelCost(model.cost_amount, model.currency_code, model.cost_estimated)
                    : null;
                  return (
                    <Group
                      key={`${model.provider}:${model.model_id}`}
                      justify="space-between"
                      align="center"
                      wrap="wrap"
                      gap="xs"
                    >
                      <Group gap="xs" wrap="wrap" style={{ minWidth: 0 }}>
                        <Text size="sm" fw={500} ff="monospace" style={{ wordBreak: 'break-all' }}>
                          {model.model_id}
                        </Text>
                        <Badge color="gray" variant="outline" size="xs">
                          {model.provider}
                        </Badge>
                        <Badge color="gray" variant="light" size="xs">
                          {t('adminAiModelCalls', { count: model.calls })}
                        </Badge>
                      </Group>
                      <Group gap="xs" wrap="wrap" align="center">
                        <Text size="xs" c="dimmed" ff="monospace">
                          {t('adminAiModelTokens', {
                            input: model.input_tokens,
                            output: model.output_tokens,
                          })}
                        </Text>
                        {formattedCost ? (
                          <Badge color="teal" variant="light" size="xs">
                            {formattedCost}
                          </Badge>
                        ) : null}
                      </Group>
                    </Group>
                  );
                })}
              </Stack>
            )}
          </Stack>
        </div>
      </Stack>
    </Tabs.Panel>
  );
}
