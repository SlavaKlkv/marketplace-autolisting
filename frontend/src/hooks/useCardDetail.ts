import { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ensureCardLocale, fetchCard, type CardDetail, type CardLocaleCode } from '../api/client';
import { localizedErrorMessage } from '../api/http';

const SUPPORTED_CARD_LOCALES: ReadonlySet<CardLocaleCode> = new Set(['ru', 'en', 'zh-CN']);

function resolveInitialLocale(language: string | undefined): CardLocaleCode {
  if (language && SUPPORTED_CARD_LOCALES.has(language as CardLocaleCode)) {
    return language as CardLocaleCode;
  }
  return 'ru';
}

export function useCardDetail(activeCardId: string | null) {
  const { i18n } = useTranslation();
  const [cardDetail, setCardDetail] = useState<CardDetail | null>(null);
  const [loadErrorCause, setLoadError] = useState<unknown | null>(null);
  const [locale, setLocale] = useState<CardLocaleCode>(() => resolveInitialLocale(i18n.language));
  const [requestText, setRequestText] = useState('');
  const [clarificationAnswers, setClarificationAnswers] = useState<Record<string, string>>({});
  const [translatingLocales, setTranslatingLocales] = useState<CardLocaleCode[]>([]);
  const requestedLocalesRef = useRef<Set<string>>(new Set());
  const activeCardIdRef = useRef<string | null>(activeCardId);
  activeCardIdRef.current = activeCardId;

  useEffect(() => {
    if (!activeCardId) {
      setCardDetail(null);
      setClarificationAnswers({});
      setTranslatingLocales([]);
      requestedLocalesRef.current.clear();
      return;
    }
    setLoadError(null);
    setTranslatingLocales([]);
    requestedLocalesRef.current.clear();
    void fetchCard(activeCardId)
      .then((detail) => {
        setCardDetail(detail);
        setClarificationAnswers({});
      })
      .catch((error: unknown) => {
        setLoadError(error);
      });
  }, [activeCardId]);

  useEffect(() => {
    if (!cardDetail) {
      return;
    }
    const targetLocaleEntry = cardDetail.locales.find((item) => item.locale === locale);
    const pendingTranslations = targetLocaleEntry?.fields?.pending_translations;
    const hasPendingTranslations =
      Boolean(pendingTranslations) &&
      typeof pendingTranslations === 'object' &&
      !Array.isArray(pendingTranslations) &&
      Object.keys(pendingTranslations as Record<string, unknown>).length > 0;
    if (targetLocaleEntry && !hasPendingTranslations) {
      return;
    }
    const targetCardId = cardDetail.card_id;
    const targetLocale = locale;
    const key = `${targetCardId}:${cardDetail.version}:${targetLocale}`;
    if (requestedLocalesRef.current.has(key)) {
      return;
    }
    requestedLocalesRef.current.add(key);
    setTranslatingLocales((current) =>
      current.includes(targetLocale) ? current : [...current, targetLocale],
    );
    void ensureCardLocale(targetCardId, targetLocale)
      .then((updated) => {
        setCardDetail((current) =>
          current && current.card_id === updated.card_id ? updated : current,
        );
      })
      .catch(() => {
        requestedLocalesRef.current.delete(key);
      })
      .finally(() => {
        if (activeCardIdRef.current === targetCardId) {
          setTranslatingLocales((current) => current.filter((item) => item !== targetLocale));
        }
      });
  }, [cardDetail, locale]);

  const activeLocale = useMemo(
    () => cardDetail?.locales.find((item) => item.locale === locale) ?? cardDetail?.locales[0],
    [cardDetail, locale],
  );

  const guard = cardDetail
    ? { version: cardDetail.version, fingerprint: cardDetail.fingerprint }
    : null;

  const setClarificationAnswer = (questionId: string, answer: string) => {
    setClarificationAnswers((current) => ({ ...current, [questionId]: answer }));
  };

  const clearClarificationAnswer = (questionId: string) => {
    setClarificationAnswers((current) => {
      const next = { ...current };
      delete next[questionId];
      return next;
    });
  };

  const reloadCardDetail = async () => {
    if (!activeCardId) {
      return null;
    }
    const detail = await fetchCard(activeCardId);
    setCardDetail(detail);
    return detail;
  };

  return {
    cardDetail,
    setCardDetail,
    locale,
    setLocale,
    activeLocale,
    translatingLocales,
    guard,
    requestText,
    setRequestText,
    clarificationAnswers,
    setClarificationAnswer,
    clearClarificationAnswer,
    reloadCardDetail,
    loadError: loadErrorCause ? localizedErrorMessage(loadErrorCause, 'uploadFailed') : null,
  };
}
