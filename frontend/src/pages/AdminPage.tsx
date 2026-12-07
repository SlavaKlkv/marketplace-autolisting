import { Stack, Text } from '@mantine/core';

import { AdminAuthSection } from '../components/sections/AdminAuthSection';
import { AdminJobDetailSection } from '../components/sections/AdminJobDetailSection';
import { AdminJobsListSection } from '../components/sections/AdminJobsListSection';
import { useAdminWorkspace } from '../hooks/useAdminWorkspace';

export function AdminPage() {
  const admin = useAdminWorkspace();

  return (
    <Stack gap="md">
      <AdminAuthSection
        token={admin.token}
        onTokenChange={admin.setToken}
        busy={admin.busy}
        onLoadJobs={() => void admin.loadJobs()}
      />

      <AdminJobsListSection jobs={admin.jobs} onOpenJob={(jobId) => void admin.openJob(jobId)} />

      <AdminJobDetailSection
        detail={admin.detail}
        evidence={admin.evidence}
        prices={admin.prices}
        selectedJobId={admin.selectedJobId}
        onSelectedJobIdChange={admin.setSelectedJobId}
        busy={admin.busy}
        onOpenJob={(jobId) => void admin.openJob(jobId)}
        onRestart={() => void admin.restart()}
      />

      {admin.status ? (
        <Text size="sm" c="dimmed">
          {admin.status}
        </Text>
      ) : null}
    </Stack>
  );
}
