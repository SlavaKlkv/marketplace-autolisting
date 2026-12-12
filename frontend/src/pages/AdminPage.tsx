import { Stack, Text } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';

import type { MetaPayload } from '../api/meta';
import { AdminAuthSection } from '../components/sections/AdminAuthSection';
import { AdminJobDetailSection } from '../components/sections/AdminJobDetailSection';
import { AdminJobsListSection } from '../components/sections/AdminJobsListSection';
import { useAdminWorkspace } from '../hooks/useAdminWorkspace';

interface AdminPageProps {
  environment?: MetaPayload['environment'];
}

export function AdminPage({ environment }: AdminPageProps) {
  const admin = useAdminWorkspace();
  const isDesktop = useMediaQuery('(min-width: 960px)') ?? false;
  const jobBusy = admin.loadingJob || admin.restarting;
  const isDetailInList = Boolean(
    admin.detail && admin.jobs.some((job) => job.id === admin.detail?.job.id),
  );
  const showSideDetail = Boolean(admin.detail && (isDesktop || !isDetailInList));

  return (
    <Stack gap="md">
      <AdminAuthSection
        token={admin.token}
        onTokenChange={admin.setToken}
        actor={admin.actor}
        onActorChange={admin.setActor}
        busy={admin.loadingJobs}
        onLoadJobs={() => void admin.loadJobs()}
        environment={environment}
      />

      <div className="mp-admin-workspace" data-has-detail={showSideDetail ? 'true' : 'false'}>
        <AdminJobsListSection
          jobs={admin.jobs}
          selectedJobId={admin.selectedJobId}
          detail={isDesktop ? null : admin.detail}
          evidence={admin.evidence}
          prices={admin.prices}
          pages={admin.pages}
          blocks={admin.blocks}
          busy={jobBusy}
          onOpenJob={(jobId) => void admin.openJob(jobId)}
          onCloseJob={admin.closeJob}
          onRestart={() => void admin.restart()}
        />

        {showSideDetail && admin.detail ? (
          <div className="mp-admin-side-detail">
            <AdminJobDetailSection
              detail={admin.detail}
              evidence={admin.evidence}
              prices={admin.prices}
              pages={admin.pages}
              blocks={admin.blocks}
              busy={jobBusy}
              onRestart={() => void admin.restart()}
              onCollapse={admin.closeJob}
            />
          </div>
        ) : null}
      </div>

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
