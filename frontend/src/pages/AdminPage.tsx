import { Stack } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import type { WheelEvent } from 'react';

import { AdminAuthSection } from '../components/sections/AdminAuthSection';
import { AdminDiagnosticsSection } from '../components/sections/AdminDiagnosticsSection';
import { AdminJobDetailSection } from '../components/sections/AdminJobDetailSection';
import { AdminJobsListSection } from '../components/sections/AdminJobsListSection';
import { useAdminWorkspace } from '../hooks/useAdminWorkspace';

/**
 * Колесо над правой панелью: пока панель сама может скроллиться в сторону
 * прокрутки — скроллим её, а когда она у конца (или её контент помещается) —
 * отдаём событие странице. Явная передача нужна, потому что наведение на
 * панель не должно «упирать» колесо: левая колонка скроллит именно страницу.
 */
function handleSideDetailWheel(event: WheelEvent<HTMLDivElement>) {
  const panel = event.currentTarget;
  // Изменение масштаба (Ctrl/Cmd + колесо) не трогаем.
  if (event.ctrlKey || event.metaKey) {
    return;
  }
  // Горизонтальный свайп/наклон колеса оставляем браузеру.
  if (Math.abs(event.deltaX) > Math.abs(event.deltaY)) {
    return;
  }
  const delta = event.deltaY;
  if (delta === 0) {
    return;
  }

  // Курсор над внутренним скролл-контейнером (например, список версий) —
  // не вмешиваемся, там своя прокрутка и своя скролл-цепочка.
  const target = event.target as HTMLElement | null;
  let inner: HTMLElement | null = target;
  while (inner && inner !== panel) {
    if (inner.scrollHeight > inner.clientHeight + 1) {
      const overflowY = getComputedStyle(inner).overflowY;
      if (overflowY === 'auto' || overflowY === 'scroll') {
        const atTop = inner.scrollTop <= 0;
        const atBottom = inner.scrollTop + inner.clientHeight >= inner.scrollHeight - 1;
        if ((delta < 0 && !atTop) || (delta > 0 && !atBottom)) {
          return;
        }
      }
    }
    inner = inner.parentElement;
  }

  const canScroll = panel.scrollHeight > panel.clientHeight + 1;
  const atTop = panel.scrollTop <= 0;
  const atBottom = panel.scrollTop + panel.clientHeight >= panel.scrollHeight - 1;
  const panelCanMove = canScroll && ((delta < 0 && !atTop) || (delta > 0 && !atBottom));
  if (panelCanMove) {
    return;
  }

  // Панель дальше не двигается — колесо отдаём странице. preventDefault нужен,
  // чтобы браузер не «докрутил» заодно и что-то горизонтальное.
  event.preventDefault();
  // В режиме строк deltaY — число строк, а не пикселей.
  const pixels = event.deltaMode === 1 ? delta * 32 : delta;
  window.scrollBy?.(0, pixels);
}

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
          loadingJob={admin.loadingJob}
          restarting={admin.restarting}
          status={admin.jobsStatus}
          onDismissStatus={() => admin.setJobsStatus(null)}
          detailStatus={admin.detailStatus}
          onDismissDetailStatus={() => admin.setDetailStatus(null)}
          onLoadJobs={() => void admin.loadJobs()}
          onOpenJob={(jobId) => void admin.openJob(jobId)}
          onCloseJob={admin.closeJob}
          onRestart={() => void admin.restart()}
          onOpenInWizard={admin.openInWizard}
        />

        {showSideDetail && admin.detail ? (
          <div className="mp-admin-side-detail" onWheel={handleSideDetailWheel}>
            <AdminJobDetailSection
              detail={admin.detail}
              evidence={admin.evidence}
              prices={admin.prices}
              pages={admin.pages}
              blocks={admin.blocks}
              qualityReport={admin.qualityReport}
              busy={jobBusy}
              restarting={admin.restarting}
              status={admin.detailStatus}
              onDismissStatus={() => admin.setDetailStatus(null)}
              onRestart={() => void admin.restart()}
              onOpenInWizard={admin.openInWizard}
              onCollapse={admin.closeJob}
            />
          </div>
        ) : null}
      </div>
    </Stack>
  );
}
