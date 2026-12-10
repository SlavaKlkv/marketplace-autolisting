import { useCallback, useEffect, useState } from 'react';

import {
  checkCardEbayReadiness,
  getEbayStatus,
  getJobEbayPublications,
  publishCardsBulkToEbay,
  publishCardToEbay,
  refreshCardEbayPublication,
  type BulkPublishResponse,
  type CardPublicationSummary,
  type EbayReadinessReport,
  type EbayStatus,
} from '../api/client';

export function useEbayPublishing(jobId: string | null) {
  const [ebayStatus, setEbayStatus] = useState<EbayStatus | null>(null);
  const [publicationsByCard, setPublicationsByCard] = useState<
    Record<string, CardPublicationSummary>
  >({});
  const [readinessByCard, setReadinessByCard] = useState<Record<string, EbayReadinessReport>>({});
  const [bulkSummary, setBulkSummary] = useState<BulkPublishResponse | null>(null);
  const [publishing, setPublishing] = useState(false);
  const [publishError, setPublishError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void getEbayStatus()
      .then((status) => {
        if (active) {
          setEbayStatus(status);
        }
      })
      .catch(() => {
        if (active) {
          setEbayStatus(null);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const reloadPublications = useCallback(async (targetJobId: string | null) => {
    if (!targetJobId) {
      setPublicationsByCard({});
      return;
    }
    try {
      const items = await getJobEbayPublications(targetJobId);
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
    void reloadPublications(jobId);
  }, [jobId, reloadPublications]);

  const checkReadiness = useCallback(
    async (cardId: string): Promise<EbayReadinessReport | null> => {
      setPublishing(true);
      setPublishError(null);
      try {
        const report = await checkCardEbayReadiness(cardId);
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
        const result = await publishCardToEbay(cardId);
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
        const response = await publishCardsBulkToEbay(cardIds);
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
        const result = await refreshCardEbayPublication(cardId);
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
    ebayStatus,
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
