import {
  createContext,
  createElement,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from 'react';

import { fetchCards, fetchJobProgress, type CardSummary, type JobProgress } from '../api/client';

export interface RecentUploadEntry {
  jobId: string;
  label: string;
  fileCount: number;
  createdAt: string;
}

const RECENT_UPLOADS_KEY = 'mp-recent-uploads';
const MAX_RECENT_UPLOADS = 8;
/** Метка записи, созданной из чата (`rememberJob` по умолчанию). */
export const RECENT_FROM_CHAT_LABEL = 'Из чата';

type ProgressListener = () => void;

interface JobProgressStore {
  getSnapshot: () => JobProgress | null;
  subscribe: (listener: ProgressListener) => () => void;
  setSnapshot: (next: JobProgress | null) => void;
}

function createJobProgressStore(): JobProgressStore {
  let snapshot: JobProgress | null = null;
  const listeners = new Set<ProgressListener>();
  return {
    getSnapshot: () => snapshot,
    subscribe: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    setSnapshot: (next) => {
      snapshot = next;
      listeners.forEach((listener) => listener());
    },
  };
}

const TERMINAL_WORKFLOW_STATUSES: ReadonlySet<string> = new Set([
  'DONE',
  'FAILED',
  'CANCELLED',
  'READY_FOR_REVIEW',
]);

function progressStructuralKey(progress: JobProgress | null): string {
  if (!progress) {
    return 'null';
  }
  return [
    progress.job_id,
    progress.workflow_status,
    progress.processing_outcome ?? '',
    progress.is_terminal ? '1' : '0',
    progress.cards_total,
    progress.cards_expected ?? '',
    progress.cards_approved,
    progress.ai_provider_rounds ?? '',
    progress.files_total ?? '',
    progress.file_round ?? '',
    progress.max_file_rounds ?? '',
    progress.retry_files_total ?? '',
  ].join(':');
}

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

export interface JobWorkspaceValue {
  jobId: string;
  jobInput: string;
  setJobInput: (value: string) => void;
  /** Structural job progress (skips volatile percent/stage tick updates). */
  progress: JobProgress | null;
  cards: CardSummary[];
  selectedIds: string[];
  activeCardId: string | null;
  setActiveCardId: (cardId: string | null) => void;
  recentUploads: RecentUploadEntry[];
  loadJob: (id: string) => Promise<void>;
  toggleCardSelection: (cardId: string, checked: boolean) => void;
  toggleAllSelection: (checked: boolean) => void;
  refreshJobData: () => Promise<void>;
  /** Оптимистично применяет статус после pause/stop/cancel, пока poll догоняет БД. */
  applyWorkflowStatus: (workflowStatus: string, processingOutcome: string) => void;
  rememberUpload: (id: string, files: File[]) => void;
  rememberJob: (id: string, label?: string) => void;
  resetWorkspace: () => void;
  progressStore: JobProgressStore;
}

const JobWorkspaceContext = createContext<JobWorkspaceValue | null>(null);

function useJobWorkspaceState(isActive = true): JobWorkspaceValue {
  const progressStore = useMemo(() => createJobProgressStore(), []);
  const [jobId, setJobId] = useState('');
  const [jobInput, setJobInput] = useState('');
  const [structuralProgress, setStructuralProgress] = useState<JobProgress | null>(null);
  const [cards, setCards] = useState<CardSummary[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [activeCardId, setActiveCardId] = useState<string | null>(null);
  const [recentUploads, setRecentUploads] = useState<RecentUploadEntry[]>(readRecentUploads);
  const cardsCountRef = useRef(0);
  const terminalRef = useRef(false);
  cardsCountRef.current = cards.length;
  terminalRef.current = structuralProgress?.is_terminal ?? false;

  const publishProgress = useCallback(
    (next: JobProgress | null) => {
      progressStore.setSnapshot(next);
      setStructuralProgress((previous) => {
        // После /cancel Redis уже выставлен, а БД может ещё быть PROCESSING —
        // не откатываем CANCELLED опросом, пока воркер не допишет терминальный статус.
        if (previous?.workflow_status === 'CANCELLED' && next != null && !next.is_terminal) {
          return previous;
        }
        if (progressStructuralKey(previous) === progressStructuralKey(next)) {
          return previous;
        }
        return next;
      });
    },
    [progressStore],
  );

  const applyWorkflowStatus = useCallback(
    (workflowStatus: string, processingOutcome: string) => {
      setStructuralProgress((previous) => {
        if (!previous) {
          return previous;
        }
        const isTerminal = TERMINAL_WORKFLOW_STATUSES.has(workflowStatus);
        const next: JobProgress = {
          ...previous,
          workflow_status: workflowStatus,
          processing_outcome: processingOutcome,
          is_terminal: isTerminal,
        };
        progressStore.setSnapshot(next);
        return next;
      });
    },
    [progressStore],
  );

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
      publishProgress(nextProgress);
      // Прогресс мог прийти раньше, чем воркер закоммитил карточки: если карточки есть
      // в прогрессе, а список пуст — дозапрашиваем их, не оставляя экран без списка.
      const expectedCards = nextProgress.cards_total ?? 0;
      if (nextCards.length === 0 && expectedCards > 0) {
        try {
          setCards(await fetchCards(normalized));
        } catch {
          setCards([]);
        }
      } else {
        setCards(nextCards);
      }
      setActiveCardId((current) => (jobId && jobId !== normalized ? null : current));
    },
    [jobId, publishProgress],
  );

  useEffect(() => {
    if (!isActive || !jobId || terminalRef.current) {
      return;
    }
    const timer = window.setInterval(() => {
      void fetchJobProgress(jobId)
        .then(async (nextProgress) => {
          publishProgress(nextProgress);
          const expectedCards = nextProgress.cards_total ?? 0;
          // Терминальная задача с пустым списком, но карточками в прогрессе — тоже дозапрашиваем.
          const missingCards = expectedCards > 0 && cardsCountRef.current === 0;
          if (expectedCards > cardsCountRef.current || nextProgress.is_terminal || missingCards) {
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
  }, [isActive, jobId, publishProgress, structuralProgress?.is_terminal]);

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

  const rememberJob = useCallback((id: string, label = RECENT_FROM_CHAT_LABEL) => {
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
    publishProgress(null);
    setCards([]);
    setSelectedIds([]);
    setActiveCardId(null);
  }, [publishProgress]);

  return useMemo(
    () => ({
      jobId,
      jobInput,
      setJobInput,
      progress: structuralProgress,
      cards,
      selectedIds,
      activeCardId,
      setActiveCardId,
      recentUploads,
      loadJob,
      toggleCardSelection,
      toggleAllSelection,
      refreshJobData,
      applyWorkflowStatus,
      rememberUpload,
      rememberJob,
      resetWorkspace,
      progressStore,
    }),
    [
      jobId,
      jobInput,
      structuralProgress,
      cards,
      selectedIds,
      activeCardId,
      recentUploads,
      loadJob,
      toggleCardSelection,
      toggleAllSelection,
      refreshJobData,
      applyWorkflowStatus,
      rememberUpload,
      rememberJob,
      resetWorkspace,
      progressStore,
    ],
  );
}

export function JobWorkspaceProvider({
  isActive,
  children,
}: {
  isActive: boolean;
  children: ReactNode;
}) {
  const value = useJobWorkspaceState(isActive);
  return createElement(JobWorkspaceContext.Provider, { value }, children);
}

export function useOptionalJobWorkspace(): JobWorkspaceValue | null {
  return useContext(JobWorkspaceContext);
}

export function useJobWorkspace(): JobWorkspaceValue {
  const context = useOptionalJobWorkspace();
  if (!context) {
    throw new Error('useJobWorkspace must be used within JobWorkspaceProvider');
  }
  return context;
}

const noopSubscribe = () => () => undefined;

export function useJobWorkspaceLiveProgress(): JobProgress | null {
  const context = useContext(JobWorkspaceContext);
  const store = context?.progressStore;
  return useSyncExternalStore(
    store?.subscribe ?? noopSubscribe,
    store?.getSnapshot ?? (() => null),
    store?.getSnapshot ?? (() => null),
  );
}

/** Записывает job_id в query string, чтобы переход из дашборда в мастер переживал перезагрузку. */
export function writeMiniAppDeepLinkJob(jobId: string) {
  if (typeof window === 'undefined') {
    return;
  }
  const params = new URLSearchParams(window.location.search);
  params.set('job_id', jobId);
  window.history.replaceState(null, '', `/?${params.toString()}`);
}

/** Убирает одноразовые deep-link параметры карточки (card_id/view), чтобы перезагрузка не открывала карточку снова. */
export function clearMiniAppDeepLinkCard() {
  if (typeof window === 'undefined') {
    return;
  }
  const params = new URLSearchParams(window.location.search);
  if (!params.has('card_id') && !params.has('view')) {
    return;
  }
  params.delete('card_id');
  params.delete('view');
  const query = params.toString();
  window.history.replaceState(null, '', `/?${query}`);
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
