import { Stack } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';

import { StatusBanner } from '../components/StatusBanner';

import { AdminAuthSection } from '../components/sections/AdminAuthSection';
import { AdminDiagnosticsSection } from '../components/sections/AdminDiagnosticsSection';
import { AdminJobDetailSection } from '../components/sections/AdminJobDetailSection';
import { AdminJobsListSection } from '../components/sections/AdminJobsListSection';
import { useAdminWorkspace } from '../hooks/useAdminWorkspace';

export function AdminPage() {
  const admin = useAdminWorkspace();
  const isDesktop = useMediaQuery('(min-width: 960px)') ?? false;
  const jobBusy = admin.loadingJob || admin.restarting;
  const isDetailInList = Boolean(
    admin.detail && admin.jobs.some((job) => job.id === admin.detail?.job.id),
  );
  const showSideDetail = Boolean(admin.detail && (isDesktop || !isDetailInList));

  return (
    <Stack gap="md">
      <AdminAuthSection actor={admin.actor} onActorChange={admin.setActor} />
      <AdminDiagnosticsSection />

      <div className="mp-admin-workspace" data-has-detail={showSideDetail ? 'true' : 'false'}>
        <AdminJobsListSection
          jobs={admin.jobs}
          selectedJobId={admin.selectedJobId}
          detail={isDesktop ? null : admin.detail}
          evidence={admin.evidence}
          prices={admin.prices}
          pages={admin.pages}
          blocks={admin.blocks}
          qualityReport={admin.qualityReport}
          busy={jobBusy}
          loadingJobs={admin.loadingJobs}
          onLoadJobs={() => void admin.loadJobs()}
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
              qualityReport={admin.qualityReport}
              busy={jobBusy}
              onRestart={() => void admin.restart()}
              onCollapse={admin.closeJob}
            />
          </div>
        ) : null}
      </div>

      {admin.status ? (
        <StatusBanner message={admin.status} floating onDismiss={() => admin.setStatus(null)} />
      ) : null}
    </Stack>
  );
}
