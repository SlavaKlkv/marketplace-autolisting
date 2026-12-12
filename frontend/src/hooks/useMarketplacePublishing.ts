import { useCallback, useEffect, useState } from 'react';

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

export function useMarketplacePublishing(jobId: string | null, isActive = true) {
  const [marketplaceStatus, setMarketplaceStatus] = useState<MarketplaceStatus | null>(null);
  const [publicationsByCard, setPublicationsByCard] = useState<
    Record<string, CardPublicationSummary>
  >({});
  const [readinessByCard, setReadinessByCard] = useState<
    Record<string, MarketplaceReadinessReport>
  >({});
  const [bulkSummary, setBulkSummary] = useState<BulkPublishResponse | null>(null);
  const [publishing, setPublishing] = useState(false);
  const [publishError, setPublishError] = useState<string | null>(null);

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
    async (cardId: string): Promise<MarketplaceReadinessReport | null> => {
      setPublishing(true);
      setPublishError(null);
      try {
        const report = await checkCardReadiness(cardId);
        setReadinessByCard((prev) => ({ ...prev, [cardId]: report }));
        return report;
      } catch (error: unknown) {
        setPublishError(error instanceof Error ? error.message : String(error));
        return null;
      } finally {
        setPublishing(false);
      }
    },
    [],
  );

  const publishSingle = useCallback(
    async (cardId: string): Promise<CardPublicationSummary | null> => {
      setPublishing(true);
      setPublishError(null);
      try {
        const result = await publishCard(cardId);
        setPublicationsByCard((prev) => ({ ...prev, [cardId]: result }));
        return result;
      } catch (error: unknown) {
        setPublishError(error instanceof Error ? error.message : String(error));
        return null;
      } finally {
        setPublishing(false);
      }
    },
    [],
  );

  const bulkPublish = useCallback(
    async (cardIds: string[]): Promise<BulkPublishResponse | null> => {
      if (cardIds.length === 0) {
        return null;
      }
      setPublishing(true);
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
        setPublishError(error instanceof Error ? error.message : String(error));
        return null;
      } finally {
        setPublishing(false);
      }
    },
    [],
  );

  const refreshPublication = useCallback(
    async (cardId: string): Promise<CardPublicationSummary | null> => {
      setPublishing(true);
      setPublishError(null);
      try {
        const result = await refreshCardPublication(cardId);
        setPublicationsByCard((prev) => ({ ...prev, [cardId]: result }));
        return result;
      } catch (error: unknown) {
        setPublishError(error instanceof Error ? error.message : String(error));
        return null;
      } finally {
        setPublishing(false);
      }
    },
    [],
  );

  return {
    marketplaceStatus,
    publicationsByCard,
    readinessByCard,
    bulkSummary,
    publishing,
    publishError,
    setBulkSummary,
    setPublishError,
    checkReadiness,
    publishSingle,
    bulkPublish,
    refreshPublication,
    reloadPublications,
  };
}
