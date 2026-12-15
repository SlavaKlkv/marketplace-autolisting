import { useCallback, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../api/client';
import type { StatusBannerTone } from '../components/StatusBanner';

export function useVersionedCardAction(options: {
  refreshJob: () => Promise<void>;
  reloadCard: () => Promise<unknown>;
}) {
  const { t } = useTranslation();
  const [status, setStatus] = useState<string | null>(null);
  const [statusTone, setStatusTone] = useState<StatusBannerTone>('success');
  const [busy, setBusy] = useState(false);

  const clearStatus = useCallback((_next?: string | null) => {
    setStatus(null);
    setStatusTone('success');
  }, []);

  const runCardAction = useCallback(
    async (action: () => Promise<unknown>, successMessage?: string): Promise<boolean> => {
      setBusy(true);
      clearStatus();
      try {
        await action();
        await options.refreshJob();
        await options.reloadCard();
        if (successMessage) {
          setStatusTone('success');
          setStatus(successMessage);
        }
        return true;
      } catch (error) {
        const code = error instanceof ApiError ? error.code : null;
        const shouldReload =
          code === 'STALE_APPROVAL' || code === 'CLARIFICATION_STALE' || code === 'STALE_CLARIFICATION';
        setStatusTone('error');
        if (code === 'STALE_APPROVAL') {
          setStatus(t('staleApproval'));
        } else {
          setStatus(error instanceof Error ? error.message : t('uploadFailed'));
        }
        if (shouldReload) {
          try {
            await options.refreshJob();
            await options.reloadCard();
          } catch {
            // Не перебиваем сообщение об ошибке
          }
        }
        return false;
      } finally {
        setBusy(false);
      }
    },
    [clearStatus, options, t],
  );

  return { status, statusTone, setStatus: clearStatus, busy, setBusy, runCardAction };
}
