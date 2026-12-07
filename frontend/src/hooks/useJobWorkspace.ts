import { useCallback, useEffect, useState } from 'react';

import { fetchCards, fetchJobProgress, type CardSummary, type JobProgress } from '../api/client';

export function useJobWorkspace() {
  const [jobId, setJobId] = useState('');
  const [jobInput, setJobInput] = useState('');
  const [progress, setProgress] = useState<JobProgress | null>(null);
  const [cards, setCards] = useState<CardSummary[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [activeCardId, setActiveCardId] = useState<string | null>(null);

  const loadJob = useCallback(async (id: string) => {
    const normalized = id.trim();
    if (!normalized) {
      return;
    }
    setJobId(normalized);
    const [nextProgress, nextCards] = await Promise.all([
      fetchJobProgress(normalized),
      fetchCards(normalized),
    ]);
    setProgress(nextProgress);
    setCards(nextCards);
    if (nextCards.length > 0) {
      setActiveCardId((current) => current ?? nextCards[0].card_id);
    }
  }, []);

  useEffect(() => {
    if (!jobId) {
      return;
    }
    const timer = window.setInterval(() => {
      void fetchJobProgress(jobId)
        .then(setProgress)
        .catch(() => undefined);
    }, 2500);
    return () => window.clearInterval(timer);
  }, [jobId]);

  const toggleCardSelection = useCallback((cardId: string, checked: boolean) => {
    setSelectedIds((current) =>
      checked ? [...current, cardId] : current.filter((id) => id !== cardId),
    );
  }, []);

  const refreshJobData = useCallback(async () => {
    if (jobId) {
      await loadJob(jobId);
    }
  }, [jobId, loadJob]);

  return {
    jobId,
    jobInput,
    setJobInput,
    progress,
    cards,
    selectedIds,
    activeCardId,
    setActiveCardId,
    loadJob,
    toggleCardSelection,
    refreshJobData,
  };
}
