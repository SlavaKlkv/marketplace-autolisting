import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  ApiError,
  fetchAdminEvidence,
  fetchAdminJob,
  fetchAdminJobs,
  fetchAdminPrices,
  restartFailedScope,
  type AdminEvidence,
  type AdminJobDetail,
  type AdminJobRow,
  type AdminPrice,
} from '../api/client';

export function useAdminWorkspace() {
  const { t } = useTranslation();
  const [token, setToken] = useState('');
  const [jobs, setJobs] = useState<AdminJobRow[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [detail, setDetail] = useState<AdminJobDetail | null>(null);
  const [evidence, setEvidence] = useState<AdminEvidence[]>([]);
  const [prices, setPrices] = useState<AdminPrice[]>([]);
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const auth = { token: token || undefined };

  const loadJobs = async () => {
    setBusy(true);
    setStatus(null);
    try {
      const rows = await fetchAdminJobs(auth);
      setJobs(rows);
      setStatus(t('adminJobsLoaded', { count: rows.length }));
    } catch (error) {
      setStatus(error instanceof ApiError ? error.message : t('adminLoadFailed'));
    } finally {
      setBusy(false);
    }
  };

  const openJob = async (jobId: string) => {
    setBusy(true);
    setStatus(null);
    try {
      const [nextDetail, nextEvidence, nextPrices] = await Promise.all([
        fetchAdminJob(jobId, auth),
        fetchAdminEvidence(jobId, auth),
        fetchAdminPrices(jobId, auth),
      ]);
      setSelectedJobId(jobId);
      setDetail(nextDetail);
      setEvidence(nextEvidence);
      setPrices(nextPrices);
    } catch (error) {
      setStatus(error instanceof ApiError ? error.message : t('adminLoadFailed'));
    } finally {
      setBusy(false);
    }
  };

  const closeJob = () => {
    setDetail(null);
    setEvidence([]);
    setPrices([]);
  };

  const restart = async () => {
    if (!selectedJobId) {
      return;
    }
    setBusy(true);
    setStatus(null);
    try {
      const result = await restartFailedScope(selectedJobId, { scope: 'failed' }, auth);
      setStatus(t('adminRestarted', { count: result.restarted.length }));
      await openJob(selectedJobId);
    } catch (error) {
      setStatus(error instanceof ApiError ? error.message : t('adminLoadFailed'));
    } finally {
      setBusy(false);
    }
  };

  return {
    token,
    setToken,
    jobs,
    selectedJobId,
    setSelectedJobId,
    detail,
    evidence,
    prices,
    status,
    busy,
    loadJobs,
    openJob,
    closeJob,
    restart,
  };
}
