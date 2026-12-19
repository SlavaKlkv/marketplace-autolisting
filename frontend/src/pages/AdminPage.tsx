import { Stack } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';

import { AdminAuthSection } from '../components/sections/AdminAuthSection';
import { AdminDiagnosticsSection } from '../components/sections/AdminDiagnosticsSection';
import { AdminJobDetailSection } from '../components/sections/AdminJobDetailSection';
import { AdminJobsListSection } from '../components/sections/AdminJobsListSection';
import { useAdminWorkspace } from '../hooks/useAdminWorkspace';
import { handleScrollChainWheel } from '../utils/wheelScrollChain';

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
        <div
          className="mp-admin-jobs-column"
          onWheel={showSideDetail ? handleScrollChainWheel : undefined}
        >
          <AdminJobsListSection
            jobs={admin.jobs}
            total={admin.jobsTotal}
            page={admin.page}
            pageSize={admin.pageSize}
            filters={admin.filters}
            selectedJobId={admin.selectedJobId}
            detail={isDesktop ? null : admin.detail}
            evidence={admin.evidence}
            prices={admin.prices}
            pages={admin.pages}
            blocks={admin.blocks}
            qualityReport={admin.qualityReport}
            busy={jobBusy}
            loadingJobs={admin.loadingJobs}
            refreshingJobs={admin.refreshingJobs}
            loadingJob={admin.loadingJob}
            restarting={admin.restarting}
            restoring={admin.restoring}
            status={admin.jobsStatus}
            onDismissStatus={() => admin.setJobsStatus(null)}
            detailStatus={admin.detailStatus}
            onDismissDetailStatus={() => admin.setDetailStatus(null)}
            onRefresh={() => admin.reloadJobs()}
            onPageChange={admin.setPage}
            onPageSizeChange={admin.setPageSize}
            onFiltersChange={admin.setFilters}
            onOpenJob={(jobId) => void admin.openJob(jobId)}
            onCloseJob={admin.closeJob}
            onRestart={() => void admin.restart()}
            onRestore={(jobId) => void admin.restoreJob(jobId)}
            onOpenInWizard={admin.openInWizard}
          />
        </div>

        {showSideDetail && admin.detail ? (
          <div className="mp-admin-side-detail" onWheel={handleScrollChainWheel}>
            <AdminJobDetailSection
              detail={admin.detail}
              evidence={admin.evidence}
              prices={admin.prices}
              pages={admin.pages}
              blocks={admin.blocks}
              qualityReport={admin.qualityReport}
              busy={jobBusy}
              restarting={admin.restarting}
              restoring={admin.restoring}
              status={admin.detailStatus}
              onDismissStatus={() => admin.setDetailStatus(null)}
              onRestart={() => void admin.restart()}
              onRestore={(jobId) => void admin.restoreJob(jobId)}
              onOpenInWizard={admin.openInWizard}
              onCollapse={admin.closeJob}
            />
          </div>
        ) : null}
      </div>
    </Stack>
  );
}
