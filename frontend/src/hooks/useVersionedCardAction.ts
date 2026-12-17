import type { LocalizedNotice } from '../i18n/types';
import { useCallback, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../api/client';
import { localizedErrorMessage } from '../api/http';
import type { StatusBannerTone } from '../components/StatusBanner';

export function useVersionedCardAction(options: {
  refreshJob: () => Promise<void>;
  reloadCard: () => Promise<unknown>;
}) {
  const { t, i18n } = useTranslation();
  const [statusSource, setStatusSource] = useState<LocalizedNotice | { error: unknown } | null>(
    null,
  );
  const [statusTone, setStatusTone] = useState<StatusBannerTone>('success');
  const [busy, setBusy] = useState(false);

  const clearStatus = useCallback(() => {
    setStatusSource(null);
    setStatusTone('success');
  }, []);

  const runCardAction = useCallback(
    async (action: () => Promise<unknown>, successMessage?: LocalizedNotice): Promise<boolean> => {
      setBusy(true);
      clearStatus();
      try {
        await action();
        await options.refreshJob();
        await options.reloadCard();
        if (successMessage) {
          setStatusTone('success');
          setStatusSource(successMessage);
        }
        return true;
      } catch (error) {
        const code = error instanceof ApiError ? error.code : null;
        const shouldReload =
          code === 'STALE_APPROVAL' ||
          code === 'CLARIFICATION_STALE' ||
          code === 'STALE_CLARIFICATION';
        setStatusTone('error');
        if (code === 'STALE_APPROVAL') {
          setStatusSource('staleApproval');
        } else {
          setStatusSource({ error });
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
    [clearStatus, options],
  );

  const status =
    typeof statusSource === 'string'
      ? i18n.exists(statusSource)
        ? t(statusSource)
        : statusSource
      : statusSource && 'error' in statusSource
        ? localizedErrorMessage(statusSource.error, 'uploadFailed')
        : statusSource
          ? t(statusSource.key, statusSource.options)
          : null;

  return { status, statusTone, setStatus: clearStatus, busy, setBusy, runCardAction };
}
