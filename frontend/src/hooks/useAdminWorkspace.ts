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

export function useAdminWorkspace() {
  const { t } = useTranslation();
  const [actor, setActor] = useState('');
  const [jobs, setJobs] = useState<AdminJobRow[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [detail, setDetail] = useState<AdminJobDetail | null>(null);
  const [evidence, setEvidence] = useState<AdminEvidence[]>([]);
  const [prices, setPrices] = useState<AdminPrice[]>([]);
  const [pages, setPages] = useState<AdminPageRow[]>([]);
  const [blocks, setBlocks] = useState<AdminBlock[]>([]);
  const [qualityReport, setQualityReport] = useState<QualityReport | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [loadingJobs, setLoadingJobs] = useState(false);
  const [loadingJob, setLoadingJob] = useState(false);
  const [restarting, setRestarting] = useState(false);
  const busy = loadingJobs || loadingJob || restarting;

  const auth = { actor: actor.trim() || undefined };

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
      setStatus(error instanceof ApiError ? error.message : t('adminLoadFailed'));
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
    status,
    setStatus,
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
