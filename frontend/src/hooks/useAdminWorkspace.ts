import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  ApiError,
  fetchAdminBlocks,
  fetchAdminEvidence,
  fetchAdminJob,
  fetchAdminJobs,
  fetchAdminPages,
  fetchAdminPrices,
  restartFailedScope,
  type AdminBlock,
  type AdminEvidence,
  type AdminJobDetail,
  type AdminJobRow,
  type AdminPageRow,
  type AdminPrice,
} from '../api/client';

export function useAdminWorkspace() {
  const { t } = useTranslation();
  const [token, setToken] = useState('');
  const [actor, setActor] = useState('');
  const [jobs, setJobs] = useState<AdminJobRow[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [detail, setDetail] = useState<AdminJobDetail | null>(null);
  const [evidence, setEvidence] = useState<AdminEvidence[]>([]);
  const [prices, setPrices] = useState<AdminPrice[]>([]);
  const [pages, setPages] = useState<AdminPageRow[]>([]);
  const [blocks, setBlocks] = useState<AdminBlock[]>([]);
  const [status, setStatus] = useState<string | null>(null);
  const [loadingJobs, setLoadingJobs] = useState(false);
  const [loadingJob, setLoadingJob] = useState(false);
  const [restarting, setRestarting] = useState(false);
  const busy = loadingJobs || loadingJob || restarting;

  const auth = { token: token || undefined, actor: actor.trim() || undefined };

  const loadJobs = async () => {
    setLoadingJobs(true);
    setStatus(null);
    try {
      const rows = await fetchAdminJobs(auth);
      setJobs(rows);
      setStatus(t('adminJobsLoaded', { count: rows.length }));
    } catch (error) {
      setStatus(error instanceof ApiError ? error.message : t('adminLoadFailed'));
    } finally {
      setLoadingJobs(false);
    }
  };

  const openJob = async (jobId: string) => {
    setLoadingJob(true);
    setStatus(null);
    try {
      const [nextDetail, nextEvidence, nextPrices, nextPages, nextBlocks] = await Promise.all([
        fetchAdminJob(jobId, auth),
        fetchAdminEvidence(jobId, auth),
        fetchAdminPrices(jobId, auth),
        fetchAdminPages(jobId, auth),
        fetchAdminBlocks(jobId, auth),
      ]);
      setSelectedJobId(jobId);
      setDetail(nextDetail);
      setEvidence(nextEvidence);
      setPrices(nextPrices);
      setPages(nextPages);
      setBlocks(nextBlocks);
    } catch (error) {
      setStatus(error instanceof ApiError ? error.message : t('adminLoadFailed'));
    } finally {
      setLoadingJob(false);
    }
  };

  const closeJob = () => {
    setDetail(null);
    setEvidence([]);
    setPrices([]);
    setPages([]);
    setBlocks([]);
  };

  const restart = async () => {
    if (!selectedJobId) {
      return;
    }
    setRestarting(true);
    setStatus(null);
    try {
      const result = await restartFailedScope(selectedJobId, { scope: 'failed' }, auth);
      setStatus(t('adminRestarted', { count: result.restarted.length }));
      await openJob(selectedJobId);
    } catch (error) {
      setStatus(error instanceof ApiError ? error.message : t('adminLoadFailed'));
    } finally {
      setRestarting(false);
    }
  };

  return {
    token,
    setToken,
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
    status,
    busy,
    loadingJobs,
    loadingJob,
    restarting,
    loadJobs,
    openJob,
    closeJob,
    restart,
  };
}
