import { Stack, Text } from '@mantine/core';

import { AdminAuthSection } from '../components/sections/AdminAuthSection';
import { AdminJobDetailSection } from '../components/sections/AdminJobDetailSection';
import { AdminJobsListSection } from '../components/sections/AdminJobsListSection';
import { useAdminWorkspace } from '../hooks/useAdminWorkspace';

export function AdminPage() {
  const admin = useAdminWorkspace();
  const jobBusy = admin.loadingJob || admin.restarting;
  const isDetailInList = Boolean(
    admin.detail && admin.jobs.some((job) => job.id === admin.detail?.job.id),
  );

  return (
    <Stack gap="md">
      <AdminAuthSection
        token={admin.token}
        onTokenChange={admin.setToken}
        busy={admin.loadingJobs}
        onLoadJobs={() => void admin.loadJobs()}
      />

      <AdminJobsListSection
        jobs={admin.jobs}
        selectedJobId={admin.selectedJobId}
        detail={admin.detail}
        evidence={admin.evidence}
        prices={admin.prices}
        busy={jobBusy}
        onOpenJob={(jobId) => void admin.openJob(jobId)}
        onCloseJob={admin.closeJob}
        onRestart={() => void admin.restart()}
      />

      {!isDetailInList ? (
        <AdminJobDetailSection
          detail={admin.detail}
          evidence={admin.evidence}
          prices={admin.prices}
          busy={jobBusy}
          onRestart={() => void admin.restart()}
          onCollapse={admin.closeJob}
        />
      ) : null}

      {admin.status ? (
        <div className="mp-surface-subtle" style={{ padding: '10px 14px' }}>
          <Text size="xs" c="dimmed">
            {admin.status}
          </Text>
        </div>
      ) : null}
    </Stack>
  );
}
