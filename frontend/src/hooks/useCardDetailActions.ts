import type { LocalizedNotice } from '../i18n/types';
import { useEffect, useState } from 'react';

import {
  deleteCardMedia,
  editCard,
  fetchFxRates,
  refreshJobFxSnapshot,
  regenerateCard,
  reviewCard,
  uploadCardMedia,
  type CardDetail,
  type CardLocaleCode,
  type FxRatesResponse,
  type RegeneratableCardField,
  type VersionGuard,
} from '../api/client';
import { STATUS_BANNER_LONG_MS, STATUS_BANNER_SHORT_MS } from '../components/StatusBanner';
import type { CardEditPatch } from '../components/sections/productCardDraft';

export type CardActiveAction = 'approve' | 'reject' | 'save' | null;

export interface FxNotice {
  tone: 'success' | 'error';
  messageKey: string;
  options?: Record<string, number>;
  durationMs: number;
}

interface UseCardDetailActionsArgs {
  cardDetail: CardDetail;
  guard: VersionGuard;
  locale: CardLocaleCode;
  onCardAction: (
    action: () => Promise<unknown>,
    successMessage?: LocalizedNotice,
  ) => Promise<boolean | void> | void;
  onAfterReview?: (decision: 'APPROVED' | 'REJECTED') => void;
}

export interface UseCardDetailActionsResult {
  activeAction: CardActiveAction;
  fxData: FxRatesResponse | null;
  fxLoading: boolean;
  fxNotice: FxNotice | null;
  setFxNotice: (notice: FxNotice | null) => void;
  cardPriceCurrency: string;
  uploadProgress: { current: number; total: number } | null;
  regeneratingFields: RegeneratableCardField[];
  regeneratingAll: boolean;
  setRegeneratingAll: (value: boolean) => void;
  regeneratedField: RegeneratableCardField | null;
  handleRefreshFx: (baseCurrency: string) => Promise<void>;
  runReview: (decision: 'APPROVED' | 'REJECTED') => void;
  handleSaveEdit: (patch: CardEditPatch) => Promise<boolean>;
  handleUploadPhotos: (files: File[]) => void;
  handleSetPrimaryPhoto: (mediaId: string) => void;
  handleDeletePhoto: (mediaId: string) => void;
  handleRegenerateField: (field: RegeneratableCardField) => void;
}

/** Действия карточки: FX-курсы, сохранение/регенерация, ревью и работа с медиа. */
export function useCardDetailActions({
  cardDetail,
  guard,
  locale,
  onCardAction,
  onAfterReview,
}: UseCardDetailActionsArgs): UseCardDetailActionsResult {
  const [activeAction, setActiveAction] = useState<CardActiveAction>(null);
  const [uploadProgress, setUploadProgress] = useState<{ current: number; total: number } | null>(
    null,
  );
  const [fxData, setFxData] = useState<FxRatesResponse | null>(null);
  const [fxLoading, setFxLoading] = useState(false);
  const [fxNotice, setFxNotice] = useState<FxNotice | null>(null);
  const [regeneratingFields, setRegeneratingFields] = useState<RegeneratableCardField[]>([]);
  const [regeneratingAll, setRegeneratingAll] = useState(false);
  const [regeneratedField, setRegeneratedField] = useState<RegeneratableCardField | null>(null);

  const cardPriceCurrency =
    typeof (cardDetail.payload?.price as { currency?: unknown } | undefined)?.currency === 'string'
      ? String((cardDetail.payload?.price as { currency?: string }).currency).toUpperCase()
      : 'RUB';

  useEffect(() => {
    setRegeneratedField(null);
    setFxNotice(null);
    setActiveAction(null);
  }, [cardDetail.card_id]);

  useEffect(() => {
    if (!regeneratedField) {
      return undefined;
    }
    const timer = window.setTimeout(() => {
      setRegeneratedField(null);
    }, 4000);
    return () => window.clearTimeout(timer);
  }, [regeneratedField]);

  useEffect(() => {
    let cancelled = false;
    void fetchFxRates(cardPriceCurrency)
      .then((data) => {
        if (!cancelled) {
          setFxData(data);
        }
      })
      .catch(() => {
        // Не блокируем карточку при недоступности курсов (например, в офлайне/тестах)
      });
    return () => {
      cancelled = true;
    };
  }, [cardDetail.card_id, cardPriceCurrency]);

  const handleRefreshFx = async (baseCurrency: string) => {
    setFxLoading(true);
    setFxNotice(null);
    try {
      const targetBase = (baseCurrency || cardPriceCurrency || 'RUB').toUpperCase();
      let snapshotResult: { new_versions: number; unchanged: number } | null = null;
      if (cardDetail.processing_job_id) {
        snapshotResult = await refreshJobFxSnapshot(cardDetail.processing_job_id);
        if (snapshotResult.new_versions > 0) {
          await onCardAction(async () => undefined);
        }
      }
      const fresh = await fetchFxRates(targetBase);
      setFxData(fresh);
      setFxNotice({
        tone: 'success',
        messageKey: snapshotResult ? 'fxRefreshed' : 'fxRatesUpdated',
        options: snapshotResult
          ? { newVersions: snapshotResult.new_versions, unchanged: snapshotResult.unchanged }
          : undefined,
        durationMs: snapshotResult ? STATUS_BANNER_LONG_MS : STATUS_BANNER_SHORT_MS,
      });
    } catch {
      setFxNotice({
        tone: 'error',
        messageKey: 'fxRefreshError',
        durationMs: STATUS_BANNER_SHORT_MS,
      });
    } finally {
      setFxLoading(false);
    }
  };

  const runReview = (decision: 'APPROVED' | 'REJECTED') => {
    const action: CardActiveAction = decision === 'APPROVED' ? 'approve' : 'reject';
    setActiveAction(action);
    void (async () => {
      try {
        const ok = await onCardAction(
          async () => {
            await reviewCard(cardDetail.card_id, {
              ...guard,
              decision,
              locale,
            });
          },
          decision === 'APPROVED' ? 'approveCardSuccess' : 'rejectCardSuccess',
        );
        if (ok !== false) {
          onAfterReview?.(decision);
        }
      } finally {
        setActiveAction(null);
      }
    })();
  };

  const handleSaveEdit = async (patch: CardEditPatch): Promise<boolean> => {
    if (Object.keys(patch).length === 0) {
      return true;
    }
    setActiveAction('save');
    try {
      const result = await onCardAction(async () => {
        await editCard(cardDetail.card_id, {
          expected_version: guard.version,
          expected_fingerprint: guard.fingerprint,
          ...patch,
        });
      });
      return result !== false;
    } finally {
      setActiveAction(null);
    }
  };

  const handleUploadPhotos = (files: File[]) => {
    if (files.length === 0) {
      return;
    }
    void onCardAction(async () => {
      try {
        for (let index = 0; index < files.length; index += 1) {
          setUploadProgress({ current: index + 1, total: files.length });
          await uploadCardMedia(cardDetail.card_id, files[index]);
        }
      } finally {
        setUploadProgress(null);
      }
    }, 'mediaUploaded');
  };

  const handleSetPrimaryPhoto = (mediaId: string) => {
    const excluded = cardDetail.media.filter((item) => item.is_excluded).map((item) => item.id);
    void onCardAction(async () => {
      await editCard(cardDetail.card_id, {
        expected_version: guard.version,
        expected_fingerprint: guard.fingerprint,
        media: { primary: mediaId, excluded },
      });
    }, 'mediaPrimaryUpdated');
  };

  const handleDeletePhoto = (mediaId: string) => {
    void onCardAction(async () => {
      await deleteCardMedia(cardDetail.card_id, mediaId);
    }, 'mediaDeleted');
  };

  const handleRegenerateField = (field: RegeneratableCardField) => {
    setRegeneratedField((current) => (current === field ? null : current));
    setRegeneratingFields((current) => (current.includes(field) ? current : [...current, field]));
    void Promise.resolve(
      onCardAction(async () => {
        await regenerateCard(cardDetail.card_id, {
          expected_version: guard.version,
          expected_fingerprint: guard.fingerprint,
          fields: [field],
          locale,
        });
      }),
    )
      .then((ok) => {
        if (ok) {
          setRegeneratedField(field);
        }
      })
      .finally(() => setRegeneratingFields((current) => current.filter((item) => item !== field)));
  };

  return {
    activeAction,
    fxData,
    fxLoading,
    fxNotice,
    setFxNotice,
    cardPriceCurrency,
    uploadProgress,
    regeneratingFields,
    regeneratingAll,
    setRegeneratingAll,
    regeneratedField,
    handleRefreshFx,
    runReview,
    handleSaveEdit,
    handleUploadPhotos,
    handleSetPrimaryPhoto,
    handleDeletePhoto,
    handleRegenerateField,
  };
}
