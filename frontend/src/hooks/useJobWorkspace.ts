import { useCallback, useEffect, useRef, useState } from 'react';

import { fetchCards, fetchJobProgress, type CardSummary, type JobProgress } from '../api/client';

export interface RecentUploadEntry {
  jobId: string;
  label: string;
  fileCount: number;
  createdAt: string;
}

const RECENT_UPLOADS_KEY = 'mp-recent-uploads';
const MAX_RECENT_UPLOADS = 8;

function readRecentUploads(): RecentUploadEntry[] {
  if (typeof window === 'undefined') {
    return [];
  }
  try {
    const raw = window.localStorage.getItem(RECENT_UPLOADS_KEY);
    if (!raw) {
      return [];
    }
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      return [];
    }
    return parsed.filter(
      (item): item is RecentUploadEntry =>
        typeof item === 'object' &&
        item !== null &&
        typeof (item as RecentUploadEntry).jobId === 'string' &&
        typeof (item as RecentUploadEntry).label === 'string' &&
        typeof (item as RecentUploadEntry).fileCount === 'number' &&
        typeof (item as RecentUploadEntry).createdAt === 'string',
    );
  } catch {
    return [];
  }
}

function writeRecentUploads(items: RecentUploadEntry[]) {
  if (typeof window === 'undefined') {
    return;
  }
  try {
    window.localStorage.setItem(RECENT_UPLOADS_KEY, JSON.stringify(items));
  } catch {
    // ignore storage errors
  }
}

export function useJobWorkspace(isActive = true) {
  const [jobId, setJobId] = useState('');
  const [jobInput, setJobInput] = useState('');
  const [progress, setProgress] = useState<JobProgress | null>(null);
  const [cards, setCards] = useState<CardSummary[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [activeCardId, setActiveCardId] = useState<string | null>(null);
  const [recentUploads, setRecentUploads] = useState<RecentUploadEntry[]>(readRecentUploads);
  const cardsCountRef = useRef(0);
  cardsCountRef.current = cards.length;

  const loadJob = useCallback(
    async (id: string) => {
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
      setActiveCardId((current) => (jobId && jobId !== normalized ? null : current));
    },
    [jobId],
  );

  useEffect(() => {
    if (!isActive || !jobId || progress?.is_terminal) {
      return;
    }
    const timer = window.setInterval(() => {
      void fetchJobProgress(jobId)
        .then(async (nextProgress) => {
          setProgress(nextProgress);
          const expectedCards = nextProgress.cards_total ?? 0;
          if (expectedCards > cardsCountRef.current || nextProgress.is_terminal) {
            try {
              const nextCards = await fetchCards(jobId);
              setCards(nextCards);
            } catch {
              // ignore transient card fetch failures during polling
            }
          }
        })
        .catch(() => undefined);
    }, 2500);
    return () => window.clearInterval(timer);
  }, [isActive, jobId, progress?.is_terminal]);

  const toggleCardSelection = useCallback((cardId: string, checked: boolean) => {
    setSelectedIds((current) =>
      checked
        ? current.includes(cardId)
          ? current
          : [...current, cardId]
        : current.filter((id) => id !== cardId),
    );
  }, []);

  const toggleAllSelection = useCallback(
    (checked: boolean) => {
      setSelectedIds(checked ? cards.map((card) => card.card_id) : []);
    },
    [cards],
  );

  const refreshJobData = useCallback(async () => {
    if (jobId) {
      await loadJob(jobId);
    }
  }, [jobId, loadJob]);

  const rememberUpload = useCallback((id: string, files: File[]) => {
    const firstFile = files[0]?.name ?? id;
    const label = files.length > 1 ? `${firstFile} (+${files.length - 1})` : firstFile;
    const entry: RecentUploadEntry = {
      jobId: id,
      label,
      fileCount: files.length,
      createdAt: new Date().toISOString(),
    };
    setRecentUploads((current) => {
      const next = [entry, ...current.filter((item) => item.jobId !== id)].slice(
        0,
        MAX_RECENT_UPLOADS,
      );
      writeRecentUploads(next);
      return next;
    });
  }, []);

  const rememberJob = useCallback((id: string, label = 'Из чата') => {
    const entry: RecentUploadEntry = {
      jobId: id,
      label,
      fileCount: 0,
      createdAt: new Date().toISOString(),
    };
    setRecentUploads((current) => {
      const next = [entry, ...current.filter((item) => item.jobId !== id)].slice(
        0,
        MAX_RECENT_UPLOADS,
      );
      writeRecentUploads(next);
      return next;
    });
  }, []);

  const resetWorkspace = useCallback(() => {
    setJobId('');
    setProgress(null);
    setCards([]);
    setSelectedIds([]);
    setActiveCardId(null);
  }, []);

  return {
    jobId,
    jobInput,
    setJobInput,
    progress,
    cards,
    selectedIds,
    activeCardId,
    setActiveCardId,
    recentUploads,
    loadJob,
    toggleCardSelection,
    toggleAllSelection,
    refreshJobData,
    rememberUpload,
    rememberJob,
    resetWorkspace,
  };
}

/** Читает deep-link параметры Mini App из query string. */
export function readMiniAppDeepLink(search = window.location.search): {
  jobId: string | null;
  view: string | null;
  cardId: string | null;
} {
  const params = new URLSearchParams(search);
  return {
    jobId: params.get('job_id'),
    view: params.get('view'),
    cardId: params.get('card_id'),
  };
}
