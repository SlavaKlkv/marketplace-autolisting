import { Badge, Button, Group, Stack, Text, TextInput, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { AdminJobRow } from '../../api/client';
import { getStatusColor, getWorkflowStatusMeta } from '../../utils/statusLabels';

interface AdminJobsListSectionProps {
  jobs: AdminJobRow[];
  selectedJobId: string | null;
  onSelectedJobIdChange: (jobId: string | null) => void;
  busy: boolean;
  onOpenJob: (jobId: string) => void;
}

export function AdminJobsListSection({
  jobs,
  selectedJobId,
  onSelectedJobIdChange,
  busy,
  onOpenJob,
}: AdminJobsListSectionProps) {
  const { t } = useTranslation();
  const trimmedCode = selectedJobId?.trim() ?? '';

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
            value={selectedJobId ?? ''}
            onChange={(event) => onSelectedJobIdChange(event.currentTarget.value || null)}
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
          <Stack gap="xs">
            {jobs.map((job) => {
              const wfMeta = getWorkflowStatusMeta(job.workflow_status, t);
              const isSelected = selectedJobId === job.id;
              return (
                <div
                  key={job.id}
                  className="mp-surface-subtle"
                  style={{
                    padding: '12px 14px',
                    borderColor: isSelected ? 'var(--accent)' : undefined,
                  }}
                >
                  <Group justify="space-between" align="center" wrap="nowrap" gap="sm">
                    <Stack gap={4} style={{ minWidth: 0, flex: 1 }}>
                      <Text size="sm" fw={600} ff="monospace" style={{ wordBreak: 'break-all' }}>
                        {job.id}
                      </Text>
                      <Group gap={6} wrap="wrap">
                        <Badge color={wfMeta.color} variant="light" size="xs">
                          {wfMeta.label}
                        </Badge>
                        {job.processing_outcome ? (
                          <Badge
                            color={getStatusColor(job.processing_outcome)}
                            variant="outline"
                            size="xs"
                          >
                            {job.processing_outcome}
                          </Badge>
                        ) : null}
                      </Group>
                      {job.error_summary ? (
                        <Text size="xs" c="red" lineClamp={2}>
                          {job.error_summary}
                        </Text>
                      ) : null}
                    </Stack>

                    <Button
                      size="compact-xs"
                      variant={isSelected ? 'filled' : 'default'}
                      onClick={() => onOpenJob(job.id)}
                      style={{ flexShrink: 0 }}
                    >
                      {t('adminOpenJob')}
                    </Button>
                  </Group>
                </div>
              );
            })}
          </Stack>
        )}
      </Stack>
    </div>
  );
}
