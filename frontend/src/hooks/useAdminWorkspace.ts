import { createContext, createElement, useContext, useState, type ReactNode } from 'react';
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
  type AdminBlock,
  type AdminEvidence,
  type AdminJobDetail,
  type AdminJobRow,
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
}

export type AdminWorkspaceValue = ReturnType<typeof useAdminWorkspaceState>;

const AdminWorkspaceContext = createContext<AdminWorkspaceValue | null>(null);

function useAdminWorkspaceState(options: AdminWorkspaceOptions = {}) {
  const jobWorkspace = useOptionalJobWorkspace();
  const [actor, setActor] = useState('');
  const [jobs, setJobs] = useState<AdminJobRow[]>([]);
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
  const [loadingJob, setLoadingJob] = useState(false);
  const [restarting, setRestarting] = useState(false);
  const busy = loadingJobs || loadingJob || restarting;

  const auth = { actor: actor.trim() || undefined };

  const loadJobs = async () => {
    setLoadingJobs(true);
    setJobsStatus(null);
    try {
      const rows = await fetchAdminJobs(auth);
      setJobs(rows);
      setJobsStatus({ messageKey: 'adminJobsLoaded', count: rows.length, tone: 'success' });
    } catch (error) {
      setJobsStatus({
        ...(error instanceof ApiError ? { error } : { messageKey: 'adminLoadFailed' }),
        tone: 'error',
      });
    } finally {
      setLoadingJobs(false);
    }
  };

  const openJob = async (jobId: string, preserveDetailStatus = false) => {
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
    loadingJob,
    restarting,
    loadJobs,
    openJob,
    closeJob,
    restart,
    openInWizard,
  };
}

export function AdminWorkspaceProvider({
  children,
  onOpenInWizard,
}: AdminWorkspaceOptions & { children: ReactNode }) {
  const value = useAdminWorkspaceState({ onOpenInWizard });
  return createElement(AdminWorkspaceContext.Provider, { value }, children);
}

export function useAdminWorkspace(): AdminWorkspaceValue {
  const context = useContext(AdminWorkspaceContext);
  if (!context) {
    throw new Error('useAdminWorkspace must be used within AdminWorkspaceProvider');
  }
  return context;
}
