import type { LocalizedNotice } from '../../../i18n/types';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  ALL_REGENERATABLE_CARD_FIELDS,
  fetchCard,
  fetchCardVersions,
  regenerateCard,
  restoreCardVersion,
  type CardDetail,
  type CardLocaleCode,
  type CardVersion,
  type VersionGuard,
} from '../../../api/client';
import { formatChangeSource } from '../cardVersionFields';
import { INITIAL_VISIBLE_VERSIONS } from './cardVersionsConstants';

const CONCURRENT_VERSION_DETAIL_FETCHES = 2;

export interface UseCardVersionsPanelOptions {
  cardId: string;
  cardVersion: number;
  cardDetail?: CardDetail;
  guard: VersionGuard;
  locale: CardLocaleCode;
  busy: boolean;
  regeneratingAll?: boolean;
  onRegeneratingAllChange?: (regenerating: boolean) => void;
  onCardAction: (
    action: () => Promise<unknown>,
    successMessage?: LocalizedNotice,
  ) => Promise<boolean | void> | void;
}

export function useCardVersionsPanel({
  cardId,
  cardVersion,
  cardDetail,
  guard,
  locale,
  busy,
  regeneratingAll: controlledRegeneratingAll,
  onRegeneratingAllChange,
  onCardAction,
}: UseCardVersionsPanelOptions) {
  const { t, i18n } = useTranslation();
  const [versionsOpen, setVersionsOpen] = useState(false);
  const [versions, setVersions] = useState<CardVersion[]>([]);
  const [loadingVersions, setLoadingVersions] = useState(false);
  const [visibleCount, setVisibleCount] = useState(INITIAL_VISIBLE_VERSIONS);
  const [expandedVersions, setExpandedVersions] = useState<Record<number, boolean>>({});
  const [versionDetails, setVersionDetails] = useState<Record<number, CardDetail>>({});
  const [loadingDetailVersions, setLoadingDetailVersions] = useState<Record<number, boolean>>({});
  const [detailErrors, setDetailErrors] = useState<Record<number, boolean>>({});
  const versionDetailsRef = useRef<Record<number, CardDetail>>({});
  versionDetailsRef.current = versionDetails;
  const loadingDetailVersionsRef = useRef<Record<number, boolean>>({});
  loadingDetailVersionsRef.current = loadingDetailVersions;
  const [restoringKey, setRestoringKey] = useState<string | null>(null);
  const [localRegeneratingAll, setLocalRegeneratingAll] = useState(false);
  const [regeneratedAll, setRegeneratedAll] = useState(false);

  const regeneratingAll = controlledRegeneratingAll ?? localRegeneratingAll;
  const setRegeneratingAll = (next: boolean) => {
    setLocalRegeneratingAll(next);
    onRegeneratingAllChange?.(next);
  };

  useEffect(() => {
    setRegeneratedAll(false);
    setExpandedVersions({});
    setVersionDetails({});
    setLoadingDetailVersions({});
    setDetailErrors({});
    setVisibleCount(INITIAL_VISIBLE_VERSIONS);
  }, [cardId]);

  useEffect(() => {
    if (!regeneratedAll) {
      return undefined;
    }
    const timer = window.setTimeout(() => {
      setRegeneratedAll(false);
    }, 4000);
    return () => window.clearTimeout(timer);
  }, [regeneratedAll]);

  useEffect(() => {
    setVersions([]);
    if (!versionsOpen) {
      return;
    }
    let cancelled = false;
    setLoadingVersions(true);
    void fetchCardVersions(cardId)
      .then((rows) => {
        if (!cancelled) {
          setVersions(rows);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setVersions([]);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingVersions(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [cardId, cardVersion, versionsOpen]);

  const orderedVersions = useMemo(
    () => [...versions].sort((a, b) => b.to_version - a.to_version),
    [versions],
  );

  const classVersionMap = useMemo(() => {
    const asc = [...versions].sort((a, b) => a.to_version - b.to_version);
    const counters = new Map<string, number>();
    const map = new Map<number, { prev: number | null; next: number }>();
    for (const ver of asc) {
      const cls = formatChangeSource(ver.change_source, t);
      const prev = counters.get(cls) ?? 0;
      const next = prev + 1;
      counters.set(cls, next);
      map.set(ver.to_version, { prev: prev > 0 ? prev : null, next });
    }
    return map;
  }, [versions, t]);

  const latestFxVersion = useMemo(
    () => orderedVersions.find((ver) => ver.change_source === 'FX_CHANGE')?.to_version ?? null,
    [orderedVersions],
  );

  const latestContentVersion = useMemo(
    () => orderedVersions.find((ver) => ver.change_source !== 'FX_CHANGE')?.to_version ?? null,
    [orderedVersions],
  );

  const visibleVersions = useMemo(
    () => orderedVersions.slice(0, visibleCount),
    [orderedVersions, visibleCount],
  );

  const remainingCount = Math.max(0, orderedVersions.length - visibleVersions.length);

  const fetchOneVersionDetail = useCallback(
    async (verNumber: number) => {
      if (cardDetail && verNumber === cardDetail.version) {
        setVersionDetails((prev) => ({ ...prev, [verNumber]: cardDetail }));
        return;
      }
      if (versionDetailsRef.current[verNumber] || loadingDetailVersionsRef.current[verNumber]) {
        return;
      }
      setLoadingDetailVersions((prev) => ({ ...prev, [verNumber]: true }));
      setDetailErrors((prev) => ({ ...prev, [verNumber]: false }));
      try {
        const detail = await fetchCard(cardId, verNumber);
        setVersionDetails((prev) => ({ ...prev, [verNumber]: detail }));
      } catch {
        setDetailErrors((prev) => ({ ...prev, [verNumber]: true }));
      } finally {
        setLoadingDetailVersions((prev) => ({ ...prev, [verNumber]: false }));
      }
    },
    [cardDetail, cardId],
  );

  const loadVersionDetailsBatch = useCallback(
    async (versionNumbers: number[]) => {
      const unique = [...new Set(versionNumbers)];
      let cursor = 0;
      const workerCount = Math.min(CONCURRENT_VERSION_DETAIL_FETCHES, unique.length || 1);

      const worker = async () => {
        while (cursor < unique.length) {
          const verNumber = unique[cursor];
          cursor += 1;
          if (verNumber === undefined) {
            continue;
          }
          await fetchOneVersionDetail(verNumber);
        }
      };

      await Promise.all(Array.from({ length: workerCount }, () => worker()));
    },
    [fetchOneVersionDetail],
  );

  const loadVersionDetail = useCallback(
    (verNumber: number) => {
      void fetchOneVersionDetail(verNumber);
    },
    [fetchOneVersionDetail],
  );

  const toggleVersionRow = (verNumber: number) => {
    setExpandedVersions((prev) => {
      const nextOpen = !prev[verNumber];
      if (nextOpen) {
        void loadVersionDetail(verNumber);
      }
      return { ...prev, [verNumber]: nextOpen };
    });
  };

  const allVisibleExpanded =
    visibleVersions.length > 0 &&
    visibleVersions.every((ver) => Boolean(expandedVersions[ver.to_version]));

  const handleToggleExpandAll = () => {
    if (allVisibleExpanded) {
      setExpandedVersions({});
      return;
    }
    const nextMap: Record<number, boolean> = {};
    for (const ver of visibleVersions) {
      nextMap[ver.to_version] = true;
    }
    setExpandedVersions(nextMap);
    void loadVersionDetailsBatch(visibleVersions.map((ver) => ver.to_version));
  };

  const handleRestore = (sourceVersion: number, fields?: string[]) => {
    const key =
      fields && fields.length > 0 ? `${sourceVersion}:${fields.join(',')}` : `${sourceVersion}:all`;
    setRestoringKey(key);
    const successMessage =
      fields && fields.length > 0
        ? { key: 'cardVersionsFieldRestored', options: { version: sourceVersion } }
        : { key: 'cardVersionsRestored', options: { version: sourceVersion } };
    void Promise.resolve(
      onCardAction(async () => {
        await restoreCardVersion(cardId, sourceVersion, {
          expected_version: guard.version,
          expected_fingerprint: guard.fingerprint,
          ...(fields && fields.length > 0 ? { fields, locale } : {}),
        });
      }, successMessage),
    ).finally(() => setRestoringKey(null));
  };

  const handleRegenerateAll = () => {
    setRegeneratedAll(false);
    setRegeneratingAll(true);
    void Promise.resolve(
      onCardAction(async () => {
        await regenerateCard(cardId, {
          expected_version: guard.version,
          expected_fingerprint: guard.fingerprint,
          fields: [...ALL_REGENERATABLE_CARD_FIELDS],
          locale,
        });
      }),
    )
      .then((ok) => {
        if (ok) {
          setRegeneratedAll(true);
        }
      })
      .finally(() => setRegeneratingAll(false));
  };

  const toggleVersionsOpen = () => {
    setVersionsOpen((prev) => !prev);
  };

  return {
    t,
    i18n,
    busy,
    cardDetail,
    locale,
    versionsOpen,
    setVersionsOpen,
    toggleVersionsOpen,
    regeneratingAll,
    regeneratedAll,
    handleRegenerateAll,
    loadingVersions,
    orderedVersions,
    visibleVersions,
    remainingCount,
    classVersionMap,
    latestFxVersion,
    latestContentVersion,
    expandedVersions,
    versionDetails,
    loadingDetailVersions,
    detailErrors,
    restoringKey,
    visibleCount,
    setVisibleCount,
    allVisibleExpanded,
    handleToggleExpandAll,
    toggleVersionRow,
    handleRestore,
  };
}
