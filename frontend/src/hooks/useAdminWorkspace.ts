import {
  createContext,
  createElement,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from 'react';
import i18n from '../i18n';

import {
  ApiError,
  fetchAdminBlocks,
  fetchAdminEvidence,
  fetchAdminJob,
  fetchAdminJobs,
  fetchAdminPages,
  fetchAdminPrices,
  fetchQualityReport,
  restartFailedScope,
  restoreAdminJob,
  type AdminBlock,
  type AdminEvidence,
  type AdminJobDetail,
  type AdminJobRow,
  type AdminJobsQuery,
  type AdminJobsSortField,
  type AdminJobsSortOrder,
  type AdminPageRow,
  type AdminPrice,
  type QualityReport,
} from '../api/client';
import { localizedApiErrorMessage } from '../api/http';
import { useOptionalJobWorkspace } from './useJobWorkspace';

export interface AdminStatusNotice {
  messageKey?: string;
  count?: number;
  error?: ApiError;
  tone: 'success' | 'error';
}

export function adminNoticeMessage(notice: AdminStatusNotice): string {
  if (notice.error) {
    return i18n.language === 'ru'
      ? notice.error.message
      : localizedApiErrorMessage(notice.error.status, notice.error.code);
  }
  return i18n.t(notice.messageKey ?? 'adminLoadFailed', { count: notice.count });
}

export interface AdminWorkspaceOptions {
  /** Переход в мастер (Mini App) на конкретную загрузку. */
  onOpenInWizard?: (jobId: string) => void;
  /** Панель открыта: список загрузок грузится сразу, без кнопки «Показать загрузки». */
  isActive?: boolean;
}

export interface AdminJobsFilters {
  workflow_status: string;
  processing_outcome: string;
  showArchived: boolean;
  sort: AdminJobsSortField;
  order: AdminJobsSortOrder;
}

export const ADMIN_JOBS_DEFAULT_SORT: AdminJobsSortField = 'created_at';
export const ADMIN_JOBS_DEFAULT_ORDER: AdminJobsSortOrder = 'desc';
export const ADMIN_JOBS_PAGE_SIZES = [5, 10, 20, 50, 100] as const;
export const ADMIN_JOBS_DEFAULT_PAGE_SIZE = 10;

export type AdminWorkspaceValue = ReturnType<typeof useAdminWorkspaceState>;

const AdminWorkspaceContext = createContext<AdminWorkspaceValue | null>(null);

function useAdminWorkspaceState(options: AdminWorkspaceOptions = {}) {
  const isActive = options.isActive ?? true;
  const jobWorkspace = useOptionalJobWorkspace();
  const [actor, setActor] = useState('');
  const [jobs, setJobs] = useState<AdminJobRow[]>([]);
  const [jobsTotal, setJobsTotal] = useState(0);
  const [page, setPageState] = useState(1);
  const [pageSize, setPageSizeState] = useState<number>(ADMIN_JOBS_DEFAULT_PAGE_SIZE);
  const [filters, setFiltersState] = useState<AdminJobsFilters>({
    workflow_status: '',
    processing_outcome: '',
    showArchived: false,
    sort: ADMIN_JOBS_DEFAULT_SORT,
    order: ADMIN_JOBS_DEFAULT_ORDER,
  });
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [detail, setDetail] = useState<AdminJobDetail | null>(null);
  const [evidence, setEvidence] = useState<AdminEvidence[]>([]);
  const [prices, setPrices] = useState<AdminPrice[]>([]);
  const [pages, setPages] = useState<AdminPageRow[]>([]);
  const [blocks, setBlocks] = useState<AdminBlock[]>([]);
  const [qualityReport, setQualityReport] = useState<QualityReport | null>(null);
  const [jobsStatus, setJobsStatus] = useState<AdminStatusNotice | null>(null);
  const [detailStatus, setDetailStatus] = useState<AdminStatusNotice | null>(null);
  const [loadingJobs, setLoadingJobs] = useState(false);
  /** Явное «Обновить»: спиннер на кнопке показываем только при ручном нажатии. */
  const [refreshingJobs, setRefreshingJobs] = useState(false);
  const [loadingJob, setLoadingJob] = useState(false);
  const [restarting, setRestarting] = useState(false);
  const [restoring, setRestoring] = useState(false);
  const [jobsReloadToken, setJobsReloadToken] = useState(0);
  const busy = loadingJobs || loadingJob || restarting || restoring;

  const actorValue = actor.trim() || undefined;

  const buildQuery = useCallback(
    (nextPage: number, nextPageSize: number, nextFilters: AdminJobsFilters): AdminJobsQuery => ({
      limit: nextPageSize,
      offset: (nextPage - 1) * nextPageSize,
      workflow_status: nextFilters.workflow_status || undefined,
      processing_outcome: nextFilters.processing_outcome || undefined,
      archived: nextFilters.showArchived ? 'all' : 'exclude',
      sort: nextFilters.sort,
      order: nextFilters.order,
    }),
    [],
  );

  const loadJobs = useCallback(
    async (
      target: {
        page?: number;
        pageSize?: number;
        filters?: AdminJobsFilters;
        quiet?: boolean;
        /** Ручное «Обновить» — кнопка получает спиннер (авто-загрузки его не мигают). */
        manual?: boolean;
      } = {},
    ) => {
      const nextPage = target.page ?? page;
      const nextPageSize = target.pageSize ?? pageSize;
      const nextFilters = target.filters ?? filters;
      setLoadingJobs(true);
      if (target.manual) {
        setRefreshingJobs(true);
      }
      if (!target.quiet) {
        setJobsStatus(null);
      }
      try {
        const data = await fetchAdminJobs(
          { actor: actorValue },
          buildQuery(nextPage, nextPageSize, nextFilters),
        );
        setJobs(data.items);
        setJobsTotal(data.total);
        // Тихие авто-загрузки (смена фильтра/страницы/архива) не показывают баннер:
        // иначе полоса «Найдено загрузок» вставляет ~64px над тулбаром и он дёргается.
        if (!target.quiet) {
          setJobsStatus({
            messageKey: 'adminJobsLoaded',
            count: data.total,
            tone: 'success',
          });
        }
      } catch (error) {
        setJobsStatus({
          ...(error instanceof ApiError ? { error } : { messageKey: 'adminLoadFailed' }),
          tone: 'error',
        });
      } finally {
        setLoadingJobs(false);
        if (target.manual) {
          setRefreshingJobs(false);
        }
      }
    },
    [actorValue, buildQuery, filters, page, pageSize],
  );

  const setPage = useCallback((nextPage: number) => {
    setPageState(nextPage);
  }, []);

  const setPageSize = useCallback((nextPageSize: number) => {
    setPageSizeState(nextPageSize);
    setPageState(1);
  }, []);

  const setFilters = useCallback((patch: Partial<AdminJobsFilters>) => {
    setFiltersState((prev) => ({ ...prev, ...patch }));
    setPageState(1);
  }, []);

  const reloadJobs = useCallback(() => {
    setJobsReloadToken((token) => token + 1);
  }, []);

  // Список грузится сразу, пока админ-панель активна, и тихо перезапрашивается
  // при смене страницы/размера/фильтров/сортировки (без баннера «Найдено загрузок»).
  useEffect(() => {
    if (!isActive) {
      return;
    }
    void loadJobs({ quiet: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isActive, page, pageSize, filters]);

  // Явное «Обновить» — с баннером результата и спиннером кнопки.
  useEffect(() => {
    if (jobsReloadToken === 0) {
      return;
    }
    void loadJobs({ manual: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobsReloadToken]);

  const openJob = async (jobId: string, preserveDetailStatus = false) => {
    const auth = { actor: actorValue };
    setLoadingJob(true);
    setJobsStatus(null);
    if (!preserveDetailStatus) {
      setDetailStatus(null);
    }
    try {
      const [nextDetail, nextEvidence, nextPrices, nextPages, nextBlocks, nextQuality] =
        await Promise.all([
          fetchAdminJob(jobId, auth),
          fetchAdminEvidence(jobId, auth),
          fetchAdminPrices(jobId, auth),
          fetchAdminPages(jobId, auth),
          fetchAdminBlocks(jobId, auth),
          fetchQualityReport(jobId).catch(() => null),
        ]);
      setSelectedJobId(jobId);
      setDetail(nextDetail);
      setEvidence(nextEvidence);
      setPrices(nextPrices);
      setPages(nextPages);
      setBlocks(nextBlocks);
      setQualityReport(nextQuality);
    } catch (error) {
      setJobsStatus({
        ...(error instanceof ApiError ? { error } : { messageKey: 'adminLoadFailed' }),
        tone: 'error',
      });
    } finally {
      setLoadingJob(false);
    }
  };

  const closeJob = () => {
    setSelectedJobId(null);
    setDetail(null);
    setEvidence([]);
    setPrices([]);
    setPages([]);
    setBlocks([]);
    setQualityReport(null);
    setDetailStatus(null);
  };

  const restart = async () => {
    if (!selectedJobId) {
      return;
    }
    const auth = { actor: actorValue };
    setRestarting(true);
    setDetailStatus(null);
    try {
      const result = await restartFailedScope(selectedJobId, { scope: 'failed' }, auth);
      setDetailStatus({
        messageKey: 'adminRestarted',
        count: result.restarted.length,
        tone: 'success',
      });
      await openJob(selectedJobId, true);
    } catch (error) {
      setDetailStatus({
        ...(error instanceof ApiError ? { error } : { messageKey: 'adminLoadFailed' }),
        tone: 'error',
      });
    } finally {
      setRestarting(false);
    }
  };

  const restoreJob = async (jobId: string) => {
    if (!jobId) {
      return;
    }
    const auth = { actor: actorValue };
    setRestoring(true);
    setDetailStatus(null);
    try {
      const restored = await restoreAdminJob(jobId, auth);
      if (detail && detail.job.id === jobId) {
        setDetail({ ...detail, job: restored });
      }
      setDetailStatus({ messageKey: 'adminJobRestored', tone: 'success' });
      await loadJobs({ quiet: true });
    } catch (error) {
      setDetailStatus({
        ...(error instanceof ApiError ? { error } : { messageKey: 'adminLoadFailed' }),
        tone: 'error',
      });
    } finally {
      setRestoring(false);
    }
  };

  const openInWizard = (jobId: string) => {
    const normalized = jobId.trim();
    if (!normalized) {
      return;
    }
    jobWorkspace?.rememberJob(normalized);
    jobWorkspace?.setJobInput(normalized);
    options.onOpenInWizard?.(normalized);
  };

  return {
    actor,
    setActor,
    jobs,
    jobsTotal,
    page,
    pageSize,
    filters,
    setPage,
    setPageSize,
    setFilters,
    selectedJobId,
    setSelectedJobId,
    detail,
    evidence,
    prices,
    pages,
    blocks,
    qualityReport,
    jobsStatus,
    setJobsStatus,
    detailStatus,
    setDetailStatus,
    busy,
    loadingJobs,
    refreshingJobs,
    loadingJob,
    restarting,
    restoring,
    loadJobs,
    reloadJobs,
    openJob,
    closeJob,
    restart,
    restoreJob,
    openInWizard,
  };
}

export function AdminWorkspaceProvider({
  children,
  onOpenInWizard,
  isActive = true,
}: AdminWorkspaceOptions & { children: ReactNode }) {
  const value = useAdminWorkspaceState({ onOpenInWizard, isActive });
  return createElement(AdminWorkspaceContext.Provider, { value }, children);
}

export function useAdminWorkspace(): AdminWorkspaceValue {
  const context = useContext(AdminWorkspaceContext);
  if (!context) {
    throw new Error('useAdminWorkspace must be used within AdminWorkspaceProvider');
  }
  return context;
}
