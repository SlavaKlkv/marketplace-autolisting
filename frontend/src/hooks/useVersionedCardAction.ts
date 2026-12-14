import { useCallback, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../api/client';

export function useVersionedCardAction(options: {
  refreshJob: () => Promise<void>;
  reloadCard: () => Promise<unknown>;
}) {
  const { t } = useTranslation();
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const runCardAction = useCallback(
    async (action: () => Promise<unknown>, successMessage?: string): Promise<boolean> => {
      setBusy(true);
      setStatus(null);
      try {
        await action();
        await options.refreshJob();
        await options.reloadCard();
        if (successMessage) {
          setStatus(successMessage);
        }
        return true;
      } catch (error) {
        if (error instanceof ApiError && error.code === 'STALE_APPROVAL') {
          setStatus(t('staleApproval'));
          try {
            await options.refreshJob();
            await options.reloadCard();
          } catch {
            // Не перебиваем сообщение о конфликте версий
          }
        } else {
          setStatus(error instanceof Error ? error.message : t('uploadFailed'));
        }
        return false;
      } finally {
        setBusy(false);
      }
    },
    [options, t],
  );

  return { status, setStatus, busy, setBusy, runCardAction };
}
