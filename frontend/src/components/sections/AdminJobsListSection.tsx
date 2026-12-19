import {
  Badge,
  Button,
  Checkbox,
  Group,
  NativeSelect,
  Stack,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { CopyIdButton } from '../CopyIdButton';
import { ListPagination } from '../ListPagination';
import { StatusBanner } from '../StatusBanner';
import { TruncatedText } from '../TruncatedText';
import {
  adminNoticeMessage,
  type AdminJobsFilters,
  type AdminStatusNotice,
} from '../../hooks/useAdminWorkspace';

import type {
  AdminBlock,
  AdminEvidence,
  AdminJobDetail,
  AdminJobRow,
  AdminJobsSortField,
  AdminJobsSortOrder,
  AdminPageRow,
  AdminPrice,
  QualityReport,
} from '../../api/client';
import { formatDateTime } from '../../utils/formatDateTime';
import { getWorkflowStatusMeta } from '../../utils/statusLabels';
import { AdminJobDetailSection } from './AdminJobDetailSection';

/**
 * Статус загрузки = человеческие группы workflow-статусов, одна опция на понятное
 * состояние. Внутри «В работе» и «Ждут решения» — вложенный фильтр «Этап»
 * (уточнение по конкретной стадии). «Результат обработки» из UI убран: его значение
 * дублировало статус (Завершено/Ошибка/Отменено) и путало фильтрацию.
 */
interface StatusStage {
  codes: readonly string[];
  labelKey: string;
}

interface StatusGroup {
  key: string;
  labelKey: string;
  /** Все workflow_status, входящие в группу (значение опции «Статус», коды через запятую). */
  codes: readonly string[];
  /** Вложенные этапы; первая опция в селекте «Этап» — «Все этапы» (значение группы). */
  stages?: readonly StatusStage[];
}

const STATUS_GROUPS: readonly StatusGroup[] = [
  {
    key: 'active',
    labelKey: 'adminStatusGroupActive',
    codes: [
      'DRAFT',
      'AWAITING_UPLOAD',
      'SCANNING',
      'PROCESSING',
      'RETRYING_FILES',
      'MATCHING',
      'WEB_ENRICHMENT',
      'GENERATING_CARDS',
      'EXPORTING',
    ],
    stages: [
      { codes: ['DRAFT', 'AWAITING_UPLOAD'], labelKey: 'wfAwaitingUploadLabel' },
      { codes: ['SCANNING'], labelKey: 'wfScanningLabel' },
      { codes: ['PROCESSING', 'RETRYING_FILES'], labelKey: 'wfProcessingLabel' },
      { codes: ['MATCHING'], labelKey: 'matchingProducts' },
      { codes: ['WEB_ENRICHMENT'], labelKey: 'webEnrichment' },
      { codes: ['GENERATING_CARDS'], labelKey: 'cardProgress' },
      { codes: ['EXPORTING'], labelKey: 'wfExportingLabel' },
    ],
  },
  {
    key: 'waiting',
    labelKey: 'adminStatusGroupWaiting',
    codes: ['PAUSED', 'AWAITING_CLARIFICATION', 'AWAITING_AI_DECISION'],
    stages: [
      { codes: ['PAUSED'], labelKey: 'wfPausedLabel' },
      { codes: ['AWAITING_CLARIFICATION'], labelKey: 'wfWaitingUserLabel' },
      { codes: ['AWAITING_AI_DECISION'], labelKey: 'aiDecisionTitle' },
    ],
  },
  { key: 'ready', labelKey: 'wfCompletedLabel', codes: ['READY_FOR_REVIEW'] },
  { key: 'partial', labelKey: 'wfPartialLabel', codes: ['PARTIALLY_APPROVED'] },
  { key: 'approved', labelKey: 'wfApprovedLabel', codes: ['APPROVED'] },
  { key: 'done', labelKey: 'wfDoneLabel', codes: ['DONE'] },
  { key: 'failed', labelKey: 'wfFailedLabel', codes: ['FAILED'] },
  { key: 'cancelled', labelKey: 'wfCancelledLabel', codes: ['CANCELLED'] },
];

function codesValue(codes: readonly string[]): string {
  return codes.join(',');
}

function parseCodes(raw: string): string[] {
  return raw
    .split(',')
    .map((code) => code.trim())
    .filter(Boolean);
}

/** Группа, чьи коды точно совпадают с выбранными; «этап» — подмножество кодов группы. */
function resolveStatusSelection(raw: string): {
  group: StatusGroup | null;
  stageGroup: StatusGroup | null;
  stage: StatusStage | null;
} {
  const selected = parseCodes(raw);
  if (selected.length === 0) {
    return { group: null, stageGroup: null, stage: null };
  }
  const group =
    STATUS_GROUPS.find(
      (item) =>
        item.codes.length === selected.length &&
        item.codes.every((code) => selected.includes(code)),
    ) ?? null;
  const stageGroup =
    group ??
    STATUS_GROUPS.find(
      (item) =>
        item.stages && selected.length > 0 && selected.every((code) => item.codes.includes(code)),
    ) ??
    null;
  const stage =
    group || !stageGroup?.stages
      ? null
      : (stageGroup.stages.find(
          (item) =>
            item.codes.length === selected.length &&
            item.codes.every((code) => selected.includes(code)),
        ) ?? null);
  return { group, stageGroup, stage };
}

const SORT_OPTIONS: readonly AdminJobsSortField[] = [
  'created_at',
  'updated_at',
  'archived_at',
  'workflow_status',
];

interface AdminJobsListSectionProps {
  jobs: AdminJobRow[];
  total?: number;
  page?: number;
  pageSize?: number;
  filters?: AdminJobsFilters;
  selectedJobId: string | null;
  detail: AdminJobDetail | null;
  evidence: AdminEvidence[];
  prices: AdminPrice[];
  pages?: AdminPageRow[];
  blocks?: AdminBlock[];
  qualityReport?: QualityReport | null;
  busy: boolean;
  loadingJobs?: boolean;
  /** Ручное «Обновить» в процессе — спиннер кнопки (авто-загрузки его не мигают). */
  refreshingJobs?: boolean;
  loadingJob?: boolean;
  restarting?: boolean;
  restoring?: boolean;
  status?: AdminStatusNotice | null;
  onDismissStatus?: () => void;
  detailStatus?: AdminStatusNotice | null;
  onDismissDetailStatus?: () => void;
  onRefresh?: () => void;
  onPageChange?: (page: number) => void;
  onPageSizeChange?: (pageSize: number) => void;
  onFiltersChange?: (patch: Partial<AdminJobsFilters>) => void;
  onOpenJob: (jobId: string) => void;
  onCloseJob: () => void;
  onRestart: () => void;
  onRestore?: (jobId: string) => void;
  onOpenInWizard?: (jobId: string) => void;
}

export function AdminJobsListSection({
  jobs,
  total,
  page = 1,
  pageSize = 10,
  filters = {
    workflow_status: '',
    processing_outcome: '',
    showArchived: false,
    sort: 'created_at',
    order: 'desc',
  },
  selectedJobId,
  detail,
  evidence,
  prices,
  pages = [],
  blocks = [],
  qualityReport = null,
  busy,
  loadingJobs = false,
  refreshingJobs = false,
  loadingJob = false,
  restarting = false,
  restoring = false,
  status = null,
  onDismissStatus,
  detailStatus = null,
  onDismissDetailStatus,
  onRefresh,
  onPageChange,
  onPageSizeChange,
  onFiltersChange,
  onOpenJob,
  onCloseJob,
  onRestart,
  onRestore,
  onOpenInWizard,
}: AdminJobsListSectionProps) {
  const { t, i18n } = useTranslation();
  const [jobIdInput, setJobIdInput] = useState('');
  const trimmedCode = jobIdInput.trim();
  const totalItems = total ?? jobs.length;
  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize));

  const sortLabel = (field: AdminJobsSortField): string => {
    switch (field) {
      case 'created_at':
        return t('adminSortCreatedAt');
      case 'updated_at':
        return t('adminSortUpdatedAt');
      case 'archived_at':
        return t('adminSortArchivedAt');
      case 'workflow_status':
        return t('adminSortWorkflowStatus');
      default:
        return t('adminSortProcessingOutcome');
    }
  };

  const toggleOrder = () => {
    const nextOrder: AdminJobsSortOrder = filters.order === 'asc' ? 'desc' : 'asc';
    onFiltersChange?.({ order: nextOrder });
  };

  const { stageGroup, stage } = resolveStatusSelection(filters.workflow_status);
  const statusSelectValue = stageGroup ? codesValue(stageGroup.codes) : '';
  const stageSelectValue = stage ? codesValue(stage.codes) : '';

  const hasActiveFilters = Boolean(
    filters.workflow_status ||
    filters.processing_outcome ||
    filters.showArchived ||
    filters.sort !== 'created_at' ||
    filters.order !== 'desc',
  );

  const handleReset = () => {
    onFiltersChange?.({
      workflow_status: '',
      processing_outcome: '',
      showArchived: false,
      sort: 'created_at',
      order: 'desc',
    });
  };

  return (
    <div className="mp-surface" style={{ padding: '24px' }}>
      <Stack gap="md">
        <Group justify="space-between" align="center" wrap="wrap" gap="xs">
          <Group gap="xs" align="center">
            <Title order={3} size="h4">
              {t('adminJobsHeading')}
            </Title>
            {totalItems > 0 ? (
              <Badge variant="light" color="gray" size="sm">
                {totalItems}
              </Badge>
            ) : null}
          </Group>
          {onRefresh ? (
            <Button size="xs" variant="default" loading={refreshingJobs} onClick={onRefresh}>
              {t('adminRefreshJobs')}
            </Button>
          ) : null}
        </Group>

        {status && onDismissStatus ? (
          <StatusBanner
            message={adminNoticeMessage(status)}
            tone={status.tone}
            onDismiss={onDismissStatus}
          />
        ) : null}

        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (!busy && trimmedCode) {
              onOpenJob(trimmedCode);
            }
          }}
        >
          <Group align="flex-end" gap="xs" wrap="nowrap">
            <TextInput
              style={{ flex: 1, minWidth: 0 }}
              label={t('adminJobIdLabel')}
              placeholder={t('jobIdPlaceholder')}
              value={jobIdInput}
              onChange={(event) => setJobIdInput(event.currentTarget.value)}
              onClick={(event) => {
                if (event.detail >= 3) {
                  event.currentTarget.select();
                }
              }}
            />
            <Button type="submit" variant="default" loading={loadingJob} disabled={!trimmedCode}>
              {t('adminOpenJob')}
            </Button>
          </Group>
        </form>

        <div className="mp-admin-jobs-toolbar">
          <div className="mp-admin-jobs-filter mp-admin-jobs-filter--status">
            <NativeSelect
              size="xs"
              label={t('adminFilterWorkflowStatus')}
              value={statusSelectValue}
              onChange={(event) =>
                onFiltersChange?.({ workflow_status: event.currentTarget.value })
              }
            >
              <option value="">{t('adminFilterAll')}</option>
              {STATUS_GROUPS.map((item) => (
                <option key={item.key} value={codesValue(item.codes)}>
                  {t(item.labelKey)}
                </option>
              ))}
            </NativeSelect>
          </div>
          {stageGroup && stageGroup.stages ? (
            <div className="mp-admin-jobs-filter mp-admin-jobs-filter--stage">
              <NativeSelect
                size="xs"
                label={t('adminFilterStage')}
                value={stageSelectValue}
                onChange={(event) =>
                  onFiltersChange?.({
                    workflow_status: event.currentTarget.value || codesValue(stageGroup.codes),
                  })
                }
              >
                <option value="">{t('adminFilterStageAll')}</option>
                {stageGroup.stages.map((item) => (
                  <option key={item.labelKey} value={codesValue(item.codes)}>
                    {t(item.labelKey)}
                  </option>
                ))}
              </NativeSelect>
            </div>
          ) : null}
          <div className="mp-admin-jobs-filter mp-admin-jobs-filter--sort">
            <NativeSelect
              size="xs"
              label={t('adminSortByLabel')}
              value={filters.sort}
              onChange={(event) =>
                onFiltersChange?.({ sort: event.currentTarget.value as AdminJobsSortField })
              }
            >
              {SORT_OPTIONS.map((field) => (
                <option key={field} value={field}>
                  {sortLabel(field)}
                </option>
              ))}
            </NativeSelect>
            <Button
              size="xs"
              variant="default"
              className="mp-admin-sort-reverse"
              aria-label={
                filters.order === 'asc' ? t('adminSortOrderAsc') : t('adminSortOrderDesc')
              }
              title={filters.order === 'asc' ? t('adminSortOrderAsc') : t('adminSortOrderDesc')}
              onClick={toggleOrder}
            >
              <span>{filters.order === 'asc' ? '↑' : '↓'}</span>
            </Button>
          </div>
          <div className="mp-admin-jobs-actions">
            <Button
              size="xs"
              variant="default"
              className="mp-admin-jobs-reset"
              disabled={!hasActiveFilters}
              onClick={handleReset}
            >
              {t('adminResetFilters')}
            </Button>
            <div className="mp-admin-jobs-archived">
              <Checkbox
                size="xs"
                label={t('adminShowArchived')}
                checked={filters.showArchived}
                onChange={(event) =>
                  onFiltersChange?.({ showArchived: event.currentTarget.checked })
                }
              />
            </div>
          </div>
        </div>

        {jobs.length === 0 ? (
          <div className="mp-surface-subtle" style={{ padding: '16px' }}>
            <Text size="sm" c="dimmed">
              {loadingJobs ? t('adminJobsLoading') : t('adminJobsEmpty')}
            </Text>
          </div>
        ) : (
          <Stack gap="sm">
            <Stack gap="xs">
              {jobs.map((job) => {
                const wfMeta = getWorkflowStatusMeta(job.workflow_status, t);
                const createdLabel = formatDateTime(job.created_at, i18n.language);
                const isSelected = selectedJobId === job.id;
                const isExpanded = detail?.job.id === job.id;
                const isArchived = Boolean(job.archived_at);
                return (
                  <div
                    key={job.id}
                    className="mp-surface-subtle"
                    data-archived={isArchived ? 'true' : undefined}
                    style={{
                      borderColor: isSelected || isExpanded ? 'var(--accent)' : undefined,
                      overflow: 'hidden',
                    }}
                  >
                    <div
                      role="button"
                      tabIndex={0}
                      aria-expanded={isExpanded}
                      onClick={(event) => {
                        if (event.detail > 1) {
                          return;
                        }
                        if (window.getSelection()?.toString()) {
                          return;
                        }
                        if (isExpanded) {
                          onCloseJob();
                          event.currentTarget.blur();
                        } else {
                          onOpenJob(job.id);
                        }
                      }}
                      onKeyDown={(event) => {
                        if (event.key === 'Enter' || event.key === ' ') {
                          event.preventDefault();
                          if (isExpanded) {
                            onCloseJob();
                            event.currentTarget.blur();
                          } else {
                            onOpenJob(job.id);
                          }
                        }
                      }}
                      style={{
                        width: '100%',
                        display: 'block',
                        padding: '12px 14px',
                        textAlign: 'left',
                        cursor: 'pointer',
                        userSelect: 'text',
                      }}
                    >
                      <Stack gap={8}>
                        <Group gap={6} align="center" justify="space-between" wrap="nowrap">
                          <Text
                            size="sm"
                            fw={600}
                            ff="monospace"
                            style={{ wordBreak: 'break-all', minWidth: 0, flex: 1 }}
                          >
                            {job.id}
                          </Text>
                          <CopyIdButton value={job.id} />
                        </Group>
                        <Stack gap={4}>
                          <Group gap={6} wrap="wrap" align="center">
                            <Badge color={wfMeta.color} variant="light" size="xs">
                              {wfMeta.label}
                            </Badge>
                            {isArchived ? (
                              <Badge color="gray" variant="outline" size="xs">
                                {t('adminArchivedBadge')}
                              </Badge>
                            ) : null}
                            {createdLabel ? (
                              <Text size="xs" c="dimmed">
                                {createdLabel}
                              </Text>
                            ) : null}
                          </Group>
                          {job.error_summary ? (
                            <TruncatedText size="xs" c="red" lines={2}>
                              {i18n.language === 'ru'
                                ? job.error_summary
                                : t(
                                    job.error_summary.includes('Загрузка не завершена')
                                      ? 'adminUploadTimedOut'
                                      : 'adminJobErrorSummary',
                                  )}
                            </TruncatedText>
                          ) : null}
                        </Stack>
                      </Stack>
                    </div>

                    {isExpanded && detail ? (
                      <div className="mp-admin-inline-detail" style={{ padding: '0 14px 12px' }}>
                        <AdminJobDetailSection
                          detail={detail}
                          evidence={evidence}
                          prices={prices}
                          pages={pages}
                          blocks={blocks}
                          qualityReport={qualityReport}
                          busy={busy}
                          restarting={restarting}
                          restoring={restoring}
                          status={detailStatus}
                          onDismissStatus={onDismissDetailStatus}
                          onRestart={onRestart}
                          onRestore={onRestore}
                          onOpenInWizard={onOpenInWizard}
                          embedded
                          onCollapse={onCloseJob}
                        />
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </Stack>

            <ListPagination
              page={page}
              totalPages={totalPages}
              pageSize={pageSize}
              totalItems={totalItems}
              onChange={(nextPage) => (onPageChange ? onPageChange(nextPage) : undefined)}
              onPageSizeChange={onPageSizeChange}
              size="sm"
              ariaLabel={t('adminJobsHeading')}
            />
          </Stack>
        )}
      </Stack>
    </div>
  );
}
