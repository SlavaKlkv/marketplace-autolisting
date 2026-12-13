import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { fetchCard, type CardDetail, type CardLocaleCode } from '../api/client';

const SUPPORTED_CARD_LOCALES: ReadonlySet<CardLocaleCode> = new Set(['ru', 'en', 'zh-CN']);

function resolveInitialLocale(language: string | undefined): CardLocaleCode {
  if (language && SUPPORTED_CARD_LOCALES.has(language as CardLocaleCode)) {
    return language as CardLocaleCode;
  }
  return 'ru';
}

export function useCardDetail(activeCardId: string | null) {
  const { t, i18n } = useTranslation();
  const [cardDetail, setCardDetail] = useState<CardDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [locale, setLocale] = useState<CardLocaleCode>(() => resolveInitialLocale(i18n.language));
  const [requestText, setRequestText] = useState('');
  const [clarificationAnswers, setClarificationAnswers] = useState<Record<string, string>>({});

  useEffect(() => {
    if (!activeCardId) {
      setCardDetail(null);
      setClarificationAnswers({});
      return;
    }
    setLoadError(null);
    void fetchCard(activeCardId)
      .then((detail) => {
        setCardDetail(detail);
        setClarificationAnswers({});
      })
      .catch((error: unknown) => {
        setLoadError(error instanceof Error ? error.message : t('uploadFailed'));
      });
  }, [activeCardId, t]);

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
    guard,
    requestText,
    setRequestText,
    clarificationAnswers,
    setClarificationAnswer,
    clearClarificationAnswer,
    reloadCardDetail,
    loadError,
  };
}
