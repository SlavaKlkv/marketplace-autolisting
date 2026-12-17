import { Badge, Button, Group, Stack, Text, TextInput, Title } from '@mantine/core';
import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { CopyIdButton } from '../CopyIdButton';
import { ListPagination } from '../ListPagination';
import { StatusBanner } from '../StatusBanner';
import { TruncatedText } from '../TruncatedText';
import { adminNoticeMessage, type AdminStatusNotice } from '../../hooks/useAdminWorkspace';

import type {
  AdminBlock,
  AdminEvidence,
  AdminJobDetail,
  AdminJobRow,
  AdminPageRow,
  AdminPrice,
  QualityReport,
} from '../../api/client';
import { formatDateTime } from '../../utils/formatDateTime';
import { getWorkflowStatusMeta } from '../../utils/statusLabels';
import { AdminJobDetailSection } from './AdminJobDetailSection';

const JOBS_PER_PAGE = 10;

interface AdminJobsListSectionProps {
  jobs: AdminJobRow[];
  selectedJobId: string | null;
  detail: AdminJobDetail | null;
  evidence: AdminEvidence[];
  prices: AdminPrice[];
  pages?: AdminPageRow[];
  blocks?: AdminBlock[];
  qualityReport?: QualityReport | null;
  busy: boolean;
  loadingJobs?: boolean;
  loadingJob?: boolean;
  restarting?: boolean;
  status?: AdminStatusNotice | null;
  onDismissStatus?: () => void;
  detailStatus?: AdminStatusNotice | null;
  onDismissDetailStatus?: () => void;
  onLoadJobs?: () => void;
  onOpenJob: (jobId: string) => void;
  onCloseJob: () => void;
  onRestart: () => void;
  onOpenInWizard?: (jobId: string) => void;
}

export function AdminJobsListSection({
  jobs,
  selectedJobId,
  detail,
  evidence,
  prices,
  pages = [],
  blocks = [],
  qualityReport = null,
  busy,
  loadingJobs = false,
  loadingJob = false,
  restarting = false,
  status = null,
  onDismissStatus,
  detailStatus = null,
  onDismissDetailStatus,
  onLoadJobs,
  onOpenJob,
  onCloseJob,
  onRestart,
  onOpenInWizard,
}: AdminJobsListSectionProps) {
  const { t, i18n } = useTranslation();
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(JOBS_PER_PAGE);
  const [jobIdInput, setJobIdInput] = useState('');
  const trimmedCode = jobIdInput.trim();
  const totalPages = Math.max(1, Math.ceil(jobs.length / pageSize));

  useEffect(() => {
    if (page > totalPages) {
      setPage(totalPages);
    }
  }, [page, totalPages]);

  useEffect(() => {
    if (!detail) {
      return;
    }
    const idx = jobs.findIndex((job) => job.id === detail.job.id);
    if (idx !== -1) {
      const targetPage = Math.floor(idx / pageSize) + 1;
      setPage((prev) => (prev === targetPage ? prev : targetPage));
    }
  }, [detail, jobs, pageSize]);

  const pageJobs = useMemo(() => {
    const start = (page - 1) * pageSize;
    return jobs.slice(start, start + pageSize);
  }, [jobs, page, pageSize]);

  return (
    <div className="mp-surface" style={{ padding: '24px' }}>
      <Stack gap="md">
        <Group justify="space-between" align="center" wrap="wrap" gap="xs">
          <Group gap="xs" align="center">
            <Title order={3} size="h4">
              {t('adminJobsHeading')}
            </Title>
            {jobs.length > 0 ? (
              <Badge variant="light" color="gray" size="sm">
                {jobs.length}
              </Badge>
            ) : null}
          </Group>
          {onLoadJobs ? (
            <Button size="sm" loading={loadingJobs} onClick={onLoadJobs}>
              {t('adminLoadJobs')}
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

        {jobs.length === 0 ? (
          <div className="mp-surface-subtle" style={{ padding: '16px' }}>
            <Text size="sm" c="dimmed">
              {t('adminJobsEmpty')}
            </Text>
          </div>
        ) : (
          <Stack gap="sm">
            <Stack gap="xs">
              {pageJobs.map((job) => {
                const wfMeta = getWorkflowStatusMeta(job.workflow_status, t);
                const createdLabel = formatDateTime(job.created_at, i18n.language);
                const isSelected = selectedJobId === job.id;
                const isExpanded = detail?.job.id === job.id;
                return (
                  <div
                    key={job.id}
                    className="mp-surface-subtle"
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
                          status={detailStatus}
                          onDismissStatus={onDismissDetailStatus}
                          onRestart={onRestart}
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
              totalItems={jobs.length}
              onChange={setPage}
              onPageSizeChange={(nextSize) => {
                setPageSize(nextSize);
                setPage(1);
              }}
              size="sm"
              ariaLabel={t('adminJobsHeading')}
            />
          </Stack>
        )}
      </Stack>
    </div>
  );
}
