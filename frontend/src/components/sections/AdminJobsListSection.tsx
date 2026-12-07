import { Button, Card, Group, Stack, Text, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { AdminJobRow } from '../../api/client';

interface AdminJobsListSectionProps {
  jobs: AdminJobRow[];
  onOpenJob: (jobId: string) => void;
}

export function AdminJobsListSection({ jobs, onOpenJob }: AdminJobsListSectionProps) {
  const { t } = useTranslation();

  return (
    <Card withBorder radius="md" padding="lg">
      <Stack gap="sm">
        <Title order={3}>{t('adminJobsHeading')}</Title>
        {jobs.length === 0 ? (
          <Text size="sm" c="dimmed">
            {t('adminJobsEmpty')}
          </Text>
        ) : (
          jobs.map((job) => (
            <Group key={job.id} justify="space-between">
              <div>
                <Text size="sm" fw={600}>
                  {job.id}
                </Text>
                <Text size="xs" c="dimmed">
                  {job.workflow_status} · {job.processing_outcome}
                </Text>
              </div>
              <Button size="xs" variant="light" onClick={() => onOpenJob(job.id)}>
                {t('adminOpenJob')}
              </Button>
            </Group>
          ))
        )}
      </Stack>
    </Card>
  );
}
