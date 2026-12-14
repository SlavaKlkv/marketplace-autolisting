import { useCallback, useEffect, useRef, useState } from 'react';
import { Badge, Button, Group, Stack, Tabs, Text, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type {
  AdminBlock,
  AdminEvidence,
  AdminJobDetail,
  AdminPageRow,
  AdminPrice,
  AdminStageRun,
  QualityReport,
} from '../../api/client';
import { getStatusColor, getWorkflowStatusMeta } from '../../utils/statusLabels';
import { CopyIdButton } from '../CopyIdButton';
import { ListPagination } from '../ListPagination';
import { StatusBanner } from '../StatusBanner';
import type { AdminStatusNotice } from '../../hooks/useAdminWorkspace';
import { useListPagination } from '../../hooks/useListPagination';

const STAGES_PER_PAGE = 10;
const ISSUES_PER_PAGE = 10;
const EVIDENCE_PER_PAGE = 10;
const PRICES_PER_PAGE = 10;
const PAGES_PER_PAGE = 10;
const BLOCKS_PER_PAGE = 10;

function hasRestartableFailedStages(stages: AdminStageRun[]): boolean {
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

function formatRatioPercent(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === '') {
    return '';
  }
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) {
    return '';
  }
  return ` (${Math.round(numeric * 100)}%)`;
}

function formatModelCost(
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

interface AdminJobDetailSectionProps {
  detail: AdminJobDetail | null;
  evidence: AdminEvidence[];
  prices: AdminPrice[];
  pages?: AdminPageRow[];
  blocks?: AdminBlock[];
  qualityReport?: QualityReport | null;
  busy: boolean;
  status?: AdminStatusNotice | null;
  onDismissStatus?: () => void;
  onRestart: () => void;
  embedded?: boolean;
  onCollapse?: () => void;
}

export function AdminJobDetailSection({
  detail,
  evidence,
  prices,
  pages = [],
  blocks = [],
  qualityReport = null,
  busy,
  status = null,
  onDismissStatus,
  onRestart,
  embedded = false,
  onCollapse,
}: AdminJobDetailSectionProps) {
  const { t } = useTranslation();
  const jobId = detail?.job.id ?? null;
  const aiModels = detail?.ai_models ?? [];
  const stages = detail?.stages ?? [];
  const issues = detail?.issues ?? [];

  const stagesPagination = useListPagination(stages, STAGES_PER_PAGE, jobId);
  const issuesPagination = useListPagination(issues, ISSUES_PER_PAGE, jobId);
  const evidencePagination = useListPagination(evidence, EVIDENCE_PER_PAGE, jobId);
  const pricesPagination = useListPagination(prices, PRICES_PER_PAGE, jobId);
  const pagesPagination = useListPagination(pages, PAGES_PER_PAGE, jobId);
  const blocksPagination = useListPagination(blocks, BLOCKS_PER_PAGE, jobId);

  const tabsListRef = useRef<HTMLDivElement | null>(null);
  const [tabsScroll, setTabsScroll] = useState({ canScrollLeft: false, canScrollRight: false });

  const updateTabsScrollState = useCallback(() => {
    const el = tabsListRef.current;
    if (!el) {
      return;
    }
    const maxScrollLeft = el.scrollWidth - el.clientWidth;
    const canScrollLeft = el.scrollLeft > 2;
    const canScrollRight = maxScrollLeft - el.scrollLeft > 2;
    setTabsScroll((prev) =>
      prev.canScrollLeft === canScrollLeft && prev.canScrollRight === canScrollRight
        ? prev
        : { canScrollLeft, canScrollRight },
    );
  }, []);

  useEffect(() => {
    const el = tabsListRef.current;
    if (!el) {
      return;
    }
    updateTabsScrollState();
    el.addEventListener('scroll', updateTabsScrollState, { passive: true });
    window.addEventListener('resize', updateTabsScrollState);
    const resizeObserver =
      typeof ResizeObserver !== 'undefined' ? new ResizeObserver(updateTabsScrollState) : null;
    resizeObserver?.observe(el);
    return () => {
      el.removeEventListener('scroll', updateTabsScrollState);
      window.removeEventListener('resize', updateTabsScrollState);
      resizeObserver?.disconnect();
    };
  }, [updateTabsScrollState, jobId]);

  const scrollTabsBy = useCallback((direction: -1 | 1) => {
    const el = tabsListRef.current;
    if (!el) {
      return;
    }
    const delta = direction * Math.max(120, Math.round(el.clientWidth * 0.65));
    if (typeof el.scrollBy === 'function') {
      el.scrollBy({ left: delta, behavior: 'smooth' });
    } else {
      el.scrollLeft += delta;
    }
  }, []);

  if (!detail) {
    return null;
  }

  const wfMeta = getWorkflowStatusMeta(detail.job.workflow_status, t);
  const canRestart = hasRestartableFailedStages(detail.stages);
  const restartButton = canRestart ? (
    <Button color="orange" variant="light" size="xs" loading={busy} onClick={onRestart}>
      {t('adminRestartFailed')}
    </Button>
  ) : null;

  const content = (
    <Stack gap="md">
      {embedded ? (
        <Group justify="space-between" align="center" wrap="wrap" gap="xs">
          <Title order={4} size="h5">
            {t('adminJobDetailHeading')}
          </Title>
          {restartButton}
        </Group>
      ) : (
        <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
          <Stack gap={4} style={{ minWidth: 0, flex: 1 }}>
            <Group gap="xs" align="center" wrap="wrap">
              <Title order={3} size="h4">
                {t('adminJobDetailHeading')}
              </Title>
              <Badge color={wfMeta.color} variant="light" size="sm">
                {wfMeta.label}
              </Badge>
            </Group>
            <Group gap={6} align="center" wrap="nowrap">
              <Text
                size="xs"
                c="dimmed"
                ff="monospace"
                style={{ wordBreak: 'break-all', minWidth: 0 }}
              >
                {detail.job.id}
              </Text>
              <CopyIdButton value={detail.job.id} />
            </Group>
          </Stack>

          {restartButton}
        </Group>
      )}

      {status && onDismissStatus ? (
        <StatusBanner message={status.message} tone={status.tone} onDismiss={onDismissStatus} />
      ) : null}

      <Group gap="xs" wrap="wrap">
        {Object.entries(detail.counts).map(([key, value]) => (
          <Badge key={key} variant="light" color="gray" size="sm">
            {key}: {value}
          </Badge>
        ))}
        <Badge variant="outline" color="gray" size="sm">
          {t('adminAiCallsLabel', { count: detail.ai_usage_calls })}
        </Badge>
      </Group>

      <Tabs defaultValue="overview" keepMounted={false}>
        <div className="mp-tabs-scroll-wrap">
          {tabsScroll.canScrollLeft && (
            <button
              type="button"
              className="mp-tabs-scroll-btn mp-tabs-scroll-btn--left"
              aria-label={t('adminTabsScrollLeft')}
              onClick={() => scrollTabsBy(-1)}
            >
              <span className="mp-tabs-scroll-icon" aria-hidden="true">
                <svg width="14" height="14" viewBox="0 0 16 16" fill="none">
                  <path
                    d="M10 3.5L5.5 8L10 12.5"
                    stroke="currentColor"
                    strokeWidth="1.75"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
              </span>
            </button>
          )}
          <Tabs.List
            ref={tabsListRef}
            className="mp-tabs-scroll-list"
            data-scroll-left={tabsScroll.canScrollLeft ? 'true' : undefined}
            data-scroll-right={tabsScroll.canScrollRight ? 'true' : undefined}
          >
            <Tabs.Tab value="overview" style={{ whiteSpace: 'nowrap', flexShrink: 0 }}>
              {t('adminTabOverview')}
            </Tabs.Tab>
            <Tabs.Tab
              value="pipeline"
              style={{ whiteSpace: 'nowrap', flexShrink: 0 }}
              rightSection={
                <Badge
                  size="xs"
                  variant="light"
                  color={detail.issues.length > 0 ? 'red' : 'gray'}
                  style={{ flexShrink: 0 }}
                >
                  {detail.stages.length + detail.issues.length}
                </Badge>
              }
            >
              {t('adminTabPipeline')}
            </Tabs.Tab>
            <Tabs.Tab
              value="extracted"
              style={{ whiteSpace: 'nowrap', flexShrink: 0 }}
              rightSection={
                <Badge size="xs" variant="light" color="gray" style={{ flexShrink: 0 }}>
                  {prices.length + evidence.length}
                </Badge>
              }
            >
              {t('adminTabExtracted')}
            </Tabs.Tab>
            <Tabs.Tab
              value="document"
              style={{ whiteSpace: 'nowrap', flexShrink: 0 }}
              rightSection={
                <Badge size="xs" variant="light" color="gray" style={{ flexShrink: 0 }}>
                  {pages.length + blocks.length}
                </Badge>
              }
            >
              {t('adminTabDocument')}
            </Tabs.Tab>
          </Tabs.List>
          {tabsScroll.canScrollRight && (
            <button
              type="button"
              className="mp-tabs-scroll-btn mp-tabs-scroll-btn--right"
              aria-label={t('adminTabsScrollRight')}
              onClick={() => scrollTabsBy(1)}
            >
              <span className="mp-tabs-scroll-icon" aria-hidden="true">
                <svg width="14" height="14" viewBox="0 0 16 16" fill="none">
                  <path
                    d="M6 3.5L10.5 8L6 12.5"
                    stroke="currentColor"
                    strokeWidth="1.75"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
              </span>
            </button>
          )}
        </div>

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
                        {formatRatioPercent(
                          qualityReport.metrics.coverage.evidence_confirmed_ratio,
                        )}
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
                        ? formatModelCost(
                            model.cost_amount,
                            model.currency_code,
                            model.cost_estimated,
                          )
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
                            <Text
                              size="sm"
                              fw={500}
                              ff="monospace"
                              style={{ wordBreak: 'break-all' }}
                            >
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

        <Tabs.Panel value="pipeline" pt="sm">
          <Stack gap="md">
            <div className="mp-surface-subtle" style={{ padding: '14px' }}>
              <Stack gap="xs">
                <Group justify="space-between" align="center">
                  <Text fw={600} size="sm">
                    {t('adminStagesHeading')}
                  </Text>
                  <Badge variant="light" color="gray" size="xs">
                    {detail.stages.length}
                  </Badge>
                </Group>
                {detail.stages.length === 0 ? (
                  <Text size="sm" c="dimmed">
                    {t('adminStagesEmpty')}
                  </Text>
                ) : (
                  <>
                    {stagesPagination.pageItems.map((stage) => (
                      <Group
                        key={stage.id}
                        justify="space-between"
                        align="center"
                        wrap="wrap"
                        gap="xs"
                      >
                        <Group gap="xs" wrap="wrap" style={{ minWidth: 0 }}>
                          <Text size="sm" fw={500}>
                            {stage.stage_name}
                          </Text>
                          <Badge color={getStatusColor(stage.status)} variant="light" size="xs">
                            {stage.status}
                          </Badge>
                          {stage.error_code ? (
                            <Badge color="red" variant="outline" size="xs">
                              {stage.error_code}
                            </Badge>
                          ) : null}
                        </Group>
                        <Text size="xs" c="dimmed">
                          {t('adminAttemptLabel', { count: stage.attempt })}
                        </Text>
                      </Group>
                    ))}
                    <ListPagination
                      page={stagesPagination.page}
                      totalPages={stagesPagination.totalPages}
                      pageSize={stagesPagination.pageSize}
                      totalItems={stagesPagination.totalItems}
                      onChange={stagesPagination.setPage}
                      onPageSizeChange={stagesPagination.setPageSize}
                      ariaLabel={t('adminStagesHeading')}
                    />
                  </>
                )}
              </Stack>
            </div>

            <div className="mp-surface-subtle" style={{ padding: '14px' }}>
              <Stack gap="xs">
                <Group justify="space-between" align="center">
                  <Text fw={600} size="sm">
                    {t('adminIssuesHeading')}
                  </Text>
                  <Badge
                    variant="light"
                    color={detail.issues.length > 0 ? 'red' : 'gray'}
                    size="xs"
                  >
                    {detail.issues.length}
                  </Badge>
                </Group>
                {detail.issues.length === 0 ? (
                  <Text size="sm" c="dimmed">
                    {t('adminIssuesEmpty')}
                  </Text>
                ) : (
                  <>
                    {issuesPagination.pageItems.map((issue) => (
                      <Group key={issue.id} align="flex-start" gap="xs" wrap="wrap">
                        <Badge color={getStatusColor(issue.severity)} variant="light" size="xs">
                          {issue.severity}
                        </Badge>
                        <Text
                          size="sm"
                          c={issue.severity === 'ERROR' ? 'red' : undefined}
                          style={{ flex: 1, minWidth: 0, wordBreak: 'break-word' }}
                        >
                          {issue.code}: {issue.message}
                        </Text>
                      </Group>
                    ))}
                    <ListPagination
                      page={issuesPagination.page}
                      totalPages={issuesPagination.totalPages}
                      pageSize={issuesPagination.pageSize}
                      totalItems={issuesPagination.totalItems}
                      onChange={issuesPagination.setPage}
                      onPageSizeChange={issuesPagination.setPageSize}
                      ariaLabel={t('adminIssuesHeading')}
                    />
                  </>
                )}
              </Stack>
            </div>
          </Stack>
        </Tabs.Panel>

        <Tabs.Panel value="extracted" pt="sm">
          <Stack gap="md">
            <div className="mp-surface-subtle" style={{ padding: '14px' }}>
              <Stack gap="xs">
                <Group justify="space-between" align="center">
                  <Text fw={600} size="sm">
                    {t('adminEvidenceHeading')}
                  </Text>
                  <Badge variant="light" color="gray" size="xs">
                    {evidence.length}
                  </Badge>
                </Group>
                {evidence.length === 0 ? (
                  <Text size="sm" c="dimmed">
                    {t('adminEvidenceEmpty')}
                  </Text>
                ) : (
                  <>
                    {evidencePagination.pageItems.map((item) => (
                      <Group
                        key={item.id}
                        justify="space-between"
                        align="center"
                        wrap="wrap"
                        gap="xs"
                      >
                        <Group gap="xs" wrap="wrap" style={{ minWidth: 0 }}>
                          <Text size="sm" fw={500}>
                            {item.target_field}
                          </Text>
                          <Badge
                            color={getStatusColor(item.association_status)}
                            variant="light"
                            size="xs"
                          >
                            {item.association_status}
                          </Badge>
                          <Badge color="gray" variant="outline" size="xs">
                            {item.source_type}
                          </Badge>
                        </Group>
                        <Text size="xs" c="dimmed" style={{ wordBreak: 'break-word' }}>
                          {item.normalized_candidate ?? item.raw_value ?? '—'}
                        </Text>
                      </Group>
                    ))}
                    <ListPagination
                      page={evidencePagination.page}
                      totalPages={evidencePagination.totalPages}
                      pageSize={evidencePagination.pageSize}
                      totalItems={evidencePagination.totalItems}
                      onChange={evidencePagination.setPage}
                      onPageSizeChange={evidencePagination.setPageSize}
                      ariaLabel={t('adminEvidenceHeading')}
                    />
                  </>
                )}
              </Stack>
            </div>

            <div className="mp-surface-subtle" style={{ padding: '14px' }}>
              <Stack gap="xs">
                <Group justify="space-between" align="center">
                  <Text fw={600} size="sm">
                    {t('adminPricesHeading')}
                  </Text>
                  <Badge variant="light" color="gray" size="xs">
                    {prices.length}
                  </Badge>
                </Group>
                {prices.length === 0 ? (
                  <Text size="sm" c="dimmed">
                    {t('adminPricesEmpty')}
                  </Text>
                ) : (
                  <>
                    {pricesPagination.pageItems.map((price) => (
                      <Group
                        key={price.id}
                        justify="space-between"
                        align="center"
                        wrap="wrap"
                        gap="xs"
                      >
                        <Text size="sm" fw={500}>
                          {price.amount ?? '—'} {price.currency_code ?? ''}
                        </Text>
                        <Badge
                          color={price.scope_confirmed ? 'teal' : 'yellow'}
                          variant="light"
                          size="xs"
                        >
                          {price.scope_confirmed
                            ? t('adminScopeConfirmed')
                            : t('adminScopeUnconfirmed')}
                        </Badge>
                      </Group>
                    ))}
                    <ListPagination
                      page={pricesPagination.page}
                      totalPages={pricesPagination.totalPages}
                      pageSize={pricesPagination.pageSize}
                      totalItems={pricesPagination.totalItems}
                      onChange={pricesPagination.setPage}
                      onPageSizeChange={pricesPagination.setPageSize}
                      ariaLabel={t('adminPricesHeading')}
                    />
                  </>
                )}
              </Stack>
            </div>
          </Stack>
        </Tabs.Panel>

        <Tabs.Panel value="document" pt="sm">
          <Stack gap="md">
            <div className="mp-surface-subtle" style={{ padding: '14px' }}>
              <Stack gap="xs">
                <Group justify="space-between" align="center">
                  <Text fw={600} size="sm">
                    {t('adminPagesHeading')}
                  </Text>
                  <Badge variant="light" color="gray" size="xs">
                    {pages.length}
                  </Badge>
                </Group>
                {pages.length === 0 ? (
                  <Text size="sm" c="dimmed">
                    {t('adminPagesEmpty')}
                  </Text>
                ) : (
                  <>
                    {pagesPagination.pageItems.map((pageRow) => (
                      <Group
                        key={pageRow.id}
                        justify="space-between"
                        align="center"
                        wrap="wrap"
                        gap="xs"
                      >
                        <Group gap="xs" wrap="wrap" style={{ minWidth: 0 }}>
                          <Text size="sm" fw={500}>
                            #{pageRow.page_number}
                          </Text>
                          <Badge
                            color={getStatusColor(pageRow.processing_status)}
                            variant="light"
                            size="xs"
                          >
                            {pageRow.processing_status}
                          </Badge>
                          {pageRow.page_role ? (
                            <Badge color="gray" variant="outline" size="xs">
                              {pageRow.page_role}
                            </Badge>
                          ) : null}
                        </Group>
                        <Text size="xs" c="dimmed" ff="monospace">
                          {pageRow.source_locator}
                        </Text>
                      </Group>
                    ))}
                    <ListPagination
                      page={pagesPagination.page}
                      totalPages={pagesPagination.totalPages}
                      pageSize={pagesPagination.pageSize}
                      totalItems={pagesPagination.totalItems}
                      onChange={pagesPagination.setPage}
                      onPageSizeChange={pagesPagination.setPageSize}
                      ariaLabel={t('adminPagesHeading')}
                    />
                  </>
                )}
              </Stack>
            </div>

            <div className="mp-surface-subtle" style={{ padding: '14px' }}>
              <Stack gap="xs">
                <Group justify="space-between" align="center">
                  <Text fw={600} size="sm">
                    {t('adminBlocksHeading')}
                  </Text>
                  <Badge variant="light" color="gray" size="xs">
                    {blocks.length}
                  </Badge>
                </Group>
                {blocks.length === 0 ? (
                  <Text size="sm" c="dimmed">
                    {t('adminBlocksEmpty')}
                  </Text>
                ) : (
                  <>
                    {blocksPagination.pageItems.map((block) => (
                      <Group
                        key={block.id}
                        justify="space-between"
                        align="center"
                        wrap="wrap"
                        gap="xs"
                      >
                        <Group gap="xs" wrap="wrap" style={{ minWidth: 0 }}>
                          <Text size="sm" fw={500}>
                            {block.block_family}/{block.block_type}
                          </Text>
                          {block.extraction_route ? (
                            <Badge color="gray" variant="outline" size="xs">
                              {block.extraction_route}
                            </Badge>
                          ) : null}
                        </Group>
                        <Text size="xs" c="dimmed" lineClamp={1} style={{ maxWidth: 260 }}>
                          {block.raw_content ?? block.source_locator}
                        </Text>
                      </Group>
                    ))}
                    <ListPagination
                      page={blocksPagination.page}
                      totalPages={blocksPagination.totalPages}
                      pageSize={blocksPagination.pageSize}
                      totalItems={blocksPagination.totalItems}
                      onChange={blocksPagination.setPage}
                      onPageSizeChange={blocksPagination.setPageSize}
                      ariaLabel={t('adminBlocksHeading')}
                    />
                  </>
                )}
              </Stack>
            </div>
          </Stack>
        </Tabs.Panel>
      </Tabs>

      {onCollapse ? (
        <Button variant="default" size="xs" fullWidth onClick={onCollapse}>
          {t('adminCollapseJob')}
        </Button>
      ) : null}
    </Stack>
  );

  if (embedded) {
    return (
      <div style={{ borderTop: '1px solid var(--border)', paddingTop: '12px' }}>{content}</div>
    );
  }

  return (
    <div className="mp-surface" style={{ padding: '24px' }}>
      {content}
    </div>
  );
}
