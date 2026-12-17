import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { localizedErrorMessage } from '../api/http';

import {
  checkCardReadiness,
  getJobPublications,
  getMarketplaceStatus,
  publishCard,
  publishCardsBulk,
  refreshCardPublication,
  type BulkPublishResponse,
  type CardPublicationSummary,
  type MarketplaceReadinessReport,
  type MarketplaceStatus,
} from '../api/client';

/** Отчёт готовности вместе с версией карточки, для которой он посчитан. */
export interface MarketplaceReadinessEntry {
  report: MarketplaceReadinessReport;
  version: number | null;
  fingerprint: string | null;
  /** Отчёт уже показан пользователю — при повторном открытии карточки баннер не показываем. */
  acknowledged: boolean;
}

export function useMarketplacePublishing(jobId: string | null, isActive = true) {
  useTranslation();
  const [marketplaceStatus, setMarketplaceStatus] = useState<MarketplaceStatus | null>(null);
  const [publicationsByCard, setPublicationsByCard] = useState<
    Record<string, CardPublicationSummary>
  >({});
  const [readinessByCard, setReadinessByCard] = useState<Record<string, MarketplaceReadinessEntry>>(
    {},
  );
  const [bulkSummary, setBulkSummary] = useState<BulkPublishResponse | null>(null);
  const [checkingReadiness, setCheckingReadiness] = useState(false);
  const [publishingSingleId, setPublishingSingleId] = useState<string | null>(null);
  const [bulkPublishing, setBulkPublishing] = useState(false);
  const [refreshingId, setRefreshingId] = useState<string | null>(null);
  const [publishErrorCause, setPublishError] = useState<unknown | null>(null);

  useEffect(() => {
    if (!isActive) {
      return;
    }
    let active = true;
    void getMarketplaceStatus()
      .then((status) => {
        if (active) {
          setMarketplaceStatus(status);
        }
      })
      .catch(() => {
        if (active) {
          setMarketplaceStatus(null);
        }
      });
    return () => {
      active = false;
    };
  }, [isActive]);

  const reloadPublications = useCallback(async (targetJobId: string | null) => {
    if (!targetJobId) {
      setPublicationsByCard({});
      return;
    }
    try {
      const items = await getJobPublications(targetJobId);
      const next: Record<string, CardPublicationSummary> = {};
      for (const item of items) {
        next[item.card_id] = item;
      }
      setPublicationsByCard(next);
    } catch {
      // не блокируем основной поток проверки при недоступности истории публикаций
    }
  }, []);

  useEffect(() => {
    setBulkSummary(null);
    setReadinessByCard({});
    setPublishError(null);
    if (isActive) {
      void reloadPublications(jobId);
    }
  }, [isActive, jobId, reloadPublications]);

  const checkReadiness = useCallback(
    async (
      cardId: string,
      cardVersion?: { version: number; fingerprint: string },
    ): Promise<MarketplaceReadinessReport | null> => {
      setCheckingReadiness(true);
      setPublishError(null);
      try {
        const report = await checkCardReadiness(cardId);
        setReadinessByCard((prev) => ({
          ...prev,
          [cardId]: {
            report,
            version: cardVersion?.version ?? null,
            fingerprint: cardVersion?.fingerprint ?? null,
            acknowledged: false,
          },
        }));
        return report;
      } catch (error: unknown) {
        setPublishError(error);
        return null;
      } finally {
        setCheckingReadiness(false);
      }
    },
    [],
  );

  /** Сбрасывает показанный отчёт готовности: карточка изменилась или отчёт уже не актуален. */
  const clearReadiness = useCallback((cardId: string) => {
    setReadinessByCard((prev) => {
      if (!(cardId in prev)) {
        return prev;
      }
      const next = { ...prev };
      delete next[cardId];
      return next;
    });
  }, []);

  /** Помечает отчёт готовности как показанный — повторно баннер по нему не всплывает. */
  const acknowledgeReadiness = useCallback((cardId: string) => {
    setReadinessByCard((prev) => {
      const entry = prev[cardId];
      if (!entry || entry.acknowledged) {
        return prev;
      }
      return { ...prev, [cardId]: { ...entry, acknowledged: true } };
    });
  }, []);

  const publishSingle = useCallback(
    async (cardId: string): Promise<CardPublicationSummary | null> => {
      setPublishingSingleId(cardId);
      setPublishError(null);
      try {
        const result = await publishCard(cardId);
        setPublicationsByCard((prev) => ({ ...prev, [cardId]: result }));
        return result;
      } catch (error: unknown) {
        setPublishError(error);
        return null;
      } finally {
        setPublishingSingleId((current) => (current === cardId ? null : current));
      }
    },
    [],
  );

  const bulkPublish = useCallback(
    async (cardIds: string[]): Promise<BulkPublishResponse | null> => {
      if (cardIds.length === 0) {
        return null;
      }
      setBulkPublishing(true);
      setPublishError(null);
      try {
        const response = await publishCardsBulk(cardIds);
        setBulkSummary(response);
        setPublicationsByCard((prev) => {
          const next = { ...prev };
          for (const item of response.results) {
            next[item.card_id] = item;
          }
          return next;
        });
        return response;
      } catch (error: unknown) {
        setPublishError(error);
        return null;
      } finally {
        setBulkPublishing(false);
      }
    },
    [],
  );

  const refreshPublication = useCallback(
    async (cardId: string): Promise<CardPublicationSummary | null> => {
      setRefreshingId(cardId);
      setPublishError(null);
      try {
        const result = await refreshCardPublication(cardId);
        setPublicationsByCard((prev) => ({ ...prev, [cardId]: result }));
        return result;
      } catch (error: unknown) {
        setPublishError(error);
        return null;
      } finally {
        setRefreshingId((current) => (current === cardId ? null : current));
      }
    },
    [],
  );

  return {
    marketplaceStatus,
    publicationsByCard,
    readinessByCard,
    bulkSummary,
    checkingReadiness,
    publishingSingleId,
    bulkPublishing,
    refreshingId,
    publishError: publishErrorCause ? localizedErrorMessage(publishErrorCause) : null,
    setBulkSummary,
    setPublishError,
    checkReadiness,
    clearReadiness,
    acknowledgeReadiness,
    publishSingle,
    bulkPublish,
    refreshPublication,
    reloadPublications,
  };
}
