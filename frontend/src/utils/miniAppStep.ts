import type { JobProgress } from '../api/client';

interface MiniAppStepInput {
  progress: JobProgress | null | undefined;
  cardsCount: number;
  forceUploadView: boolean;
}

/**
 * Текущий шаг мастера Mini App: 1 — загрузка, 2 — обработка, 3 — ревью.
 * Принудительная форма загрузки или статус AWAITING_UPLOAD всегда дают шаг 1.
 */
export function resolveMiniAppStep({
  progress,
  cardsCount,
  forceUploadView,
}: MiniAppStepInput): 1 | 2 | 3 {
  const hasActiveJob = Boolean(progress) || cardsCount > 0;
  const awaitingUpload = forceUploadView || progress?.workflow_status === 'AWAITING_UPLOAD';
  if (!hasActiveJob || awaitingUpload) {
    return 1;
  }
  if (progress?.workflow_status === 'CANCELLED') {
    return 2;
  }
  return cardsCount > 0 || progress?.is_terminal ? 3 : 2;
}
