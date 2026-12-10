import { Badge, Button, Group, Pagination, Stack, Text, TextInput, Title } from '@mantine/core';
import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { AdminEvidence, AdminJobDetail, AdminJobRow, AdminPrice } from '../../api/client';
import { getWorkflowStatusMeta } from '../../utils/statusLabels';
import { AdminJobDetailSection } from './AdminJobDetailSection';

const JOBS_PER_PAGE = 10;

interface AdminJobsListSectionProps {
  jobs: AdminJobRow[];
  selectedJobId: string | null;
  detail: AdminJobDetail | null;
  evidence: AdminEvidence[];
  prices: AdminPrice[];
  busy: boolean;
  onOpenJob: (jobId: string) => void;
  onCloseJob: () => void;
  onRestart: () => void;
}

export function AdminJobsListSection({
  jobs,
  selectedJobId,
  detail,
  evidence,
  prices,
  busy,
  onOpenJob,
  onCloseJob,
  onRestart,
}: AdminJobsListSectionProps) {
  const { t } = useTranslation();
  const [page, setPage] = useState(1);
  const [jobIdInput, setJobIdInput] = useState('');
  const trimmedCode = jobIdInput.trim();
  const totalPages = Math.max(1, Math.ceil(jobs.length / JOBS_PER_PAGE));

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
      const targetPage = Math.floor(idx / JOBS_PER_PAGE) + 1;
      setPage((prev) => (prev === targetPage ? prev : targetPage));
    }
  }, [detail, jobs]);

  const pageJobs = useMemo(() => {
    const start = (page - 1) * JOBS_PER_PAGE;
    return jobs.slice(start, start + JOBS_PER_PAGE);
  }, [jobs, page]);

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
        </Group>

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
          <Button
            variant="default"
            loading={busy}
            disabled={!trimmedCode}
            onClick={() => trimmedCode && onOpenJob(trimmedCode)}
          >
            {t('adminOpenJob')}
          </Button>
        </Group>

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
                        } else {
                          onOpenJob(job.id);
                        }
                      }}
                      onKeyDown={(event) => {
                        if (event.key === 'Enter' || event.key === ' ') {
                          event.preventDefault();
                          if (isExpanded) {
                            onCloseJob();
                          } else {
                            onOpenJob(job.id);
                          }
                        }
                      }}
                      style={{
                        width: '100%',
                        display: 'block',
                        padding: '12px 14px 6px',
                        textAlign: 'left',
                        cursor: 'pointer',
                        userSelect: 'text',
                      }}
                    >
                      <Text size="sm" fw={600} ff="monospace" style={{ wordBreak: 'break-all' }}>
                        {job.id}
                      </Text>
                    </div>

                    <div style={{ padding: '2px 14px 12px' }}>
                      <Stack gap={4}>
                        <Group gap={6} wrap="wrap">
                          <Badge color={wfMeta.color} variant="light" size="xs">
                            {wfMeta.label}
                          </Badge>
                        </Group>
                        {job.error_summary ? (
                          <Text size="xs" c="red" lineClamp={2}>
                            {job.error_summary}
                          </Text>
                        ) : null}
                      </Stack>
                    </div>

                    {isExpanded && detail ? (
                      <div style={{ padding: '0 14px 12px' }}>
                        <AdminJobDetailSection
                          detail={detail}
                          evidence={evidence}
                          prices={prices}
                          busy={busy}
                          onRestart={onRestart}
                          embedded
                          onCollapse={onCloseJob}
                        />
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </Stack>

            {totalPages > 1 ? (
              <Group justify="space-between" align="center" wrap="wrap">
                <Text size="xs" c="dimmed">
                  {t('cardsPaginationLabel', {
                    page,
                    total: totalPages,
                    perPage: JOBS_PER_PAGE,
                  })}
                </Text>
                <Pagination
                  total={totalPages}
                  value={page}
                  onChange={setPage}
                  size="sm"
                  aria-label={t('adminJobsHeading')}
                />
              </Group>
            ) : null}
          </Stack>
        )}
      </Stack>
    </div>
  );
}
