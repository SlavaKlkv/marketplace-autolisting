import { type ReactNode, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

/** Длительность автоскрытия для коротких уведомлений («Сохранено», «Готово» и т.п.). */
export const STATUS_BANNER_SHORT_MS = 4000;

/** Длительность автоскрытия для подробных уведомлений (счётчики версий, изменений, статусы). */
export const STATUS_BANNER_LONG_MS = 6000;

/** Длительность автоскрытия для развёрнутых уведомлений со списками или несколькими строками. */
export const STATUS_BANNER_EXTENDED_MS = 8000;

export type StatusBannerTone = 'success' | 'warning' | 'error' | 'neutral';

export interface StatusBannerProps {
  /** Основной текст уведомления. */
  message?: string;
  /** Опциональный заголовок уведомления. */
  title?: string;
  /** Произвольное содержимое (списки, ссылки, кнопки). */
  children?: ReactNode;
  /** Тон уведомления: определяет цвет верхней и левой полосы. */
  tone?: StatusBannerTone;
  /**
   * Длительность автоскрытия в мс. Для tone="error" (danger) автоскрытие всегда отключено —
   * только ручное закрытие. Передайте null, чтобы отключить автоскрытие.
   */
  durationMs?: number | null;
  /** Принудительно показывать баннер поверх viewport. */
  floating?: boolean;
  /**
   * Автоматически переводить баннер в floating-режим, если его место в потоке находится
   * вне зоны видимости экрана (по умолчанию true для закрываемых уведомлений).
   */
  ensureVisible?: boolean;
  /** Ключ сброса внутреннего состояния скрытия для неуправляемого баннера (без onDismiss). */
  resetKey?: string | number;
  /** Показывать ли кнопку закрытия (по умолчанию true). */
  dismissible?: boolean;
  onDismiss?: () => void;
}

/** Определяет, находится ли якорное место баннера за пределами видимого viewport. */
function isAnchorOutsideViewport(el: HTMLElement): boolean {
  const rect = el.getBoundingClientRect();
  // В jsdom без layout-движка все координаты нулевые — считаем элемент в зоне видимости.
  if (rect.top === 0 && rect.bottom === 0 && rect.width === 0 && rect.height === 0) {
    return false;
  }
  const viewportHeight = window.innerHeight || document.documentElement.clientHeight;
  return rect.bottom <= 0 || rect.top >= viewportHeight;
}

/**
 * Единый статусный баннер с верхней и левой акцентной полосой, вертикально
 * центрированным крестиком закрытия, автоскрытием (кроме danger/error),
 * паузой при наведении и авто-показом поверх экрана, если место в потоке вне viewport.
 */
export function StatusBanner({
  message,
  title,
  children,
  tone = 'success',
  durationMs = STATUS_BANNER_SHORT_MS,
  floating = false,
  ensureVisible,
  resetKey,
  dismissible = true,
  onDismiss,
}: StatusBannerProps) {
  const { t } = useTranslation();
  const [hovered, setHovered] = useState(false);
  const [selfDismissed, setSelfDismissed] = useState(false);
  const [autoFloating, setAutoFloating] = useState(false);
  const anchorRef = useRef<HTMLDivElement | null>(null);
  const onDismissRef = useRef(onDismiss);

  const shouldEnsureVisible = ensureVisible ?? dismissible;

  useEffect(() => {
    onDismissRef.current = onDismiss;
  }, [onDismiss]);

  useEffect(() => {
    setSelfDismissed(false);
  }, [message, title, resetKey]);

  useEffect(() => {
    if (floating || !shouldEnsureVisible || selfDismissed) {
      setAutoFloating(false);
      return undefined;
    }

    const updateVisibility = () => {
      const anchor = anchorRef.current;
      if (!anchor) {
        return;
      }
      setAutoFloating(isAnchorOutsideViewport(anchor));
    };

    updateVisibility();
    window.addEventListener('scroll', updateVisibility, { passive: true });
    window.addEventListener('resize', updateVisibility);
    return () => {
      window.removeEventListener('scroll', updateVisibility);
      window.removeEventListener('resize', updateVisibility);
    };
  }, [floating, shouldEnsureVisible, selfDismissed, message, title, resetKey]);

  const handleDismiss = () => {
    if (onDismissRef.current) {
      onDismissRef.current();
    } else {
      setSelfDismissed(true);
    }
  };

  // Красные danger-уведомления закрываются только вручную.
  const canAutoHide = tone !== 'error' && durationMs !== null && durationMs > 0 && dismissible;

  useEffect(() => {
    if (!canAutoHide || hovered || selfDismissed) {
      return undefined;
    }
    const timer = window.setTimeout(() => {
      if (onDismissRef.current) {
        onDismissRef.current();
      } else {
        setSelfDismissed(true);
      }
    }, durationMs);
    return () => window.clearTimeout(timer);
  }, [canAutoHide, message, title, resetKey, durationMs, hovered, selfDismissed]);

  if (selfDismissed) {
    return null;
  }

  const isFloating = floating || autoFloating;

  return (
    <div ref={anchorRef} className="mp-status-banner-anchor">
      <div
        className="mp-status-banner"
        data-tone={tone}
        data-floating={isFloating ? 'true' : undefined}
        role={tone === 'error' ? 'alert' : 'status'}
        aria-live={tone === 'error' ? 'assertive' : 'polite'}
        onMouseEnter={() => setHovered(true)}
        onMouseLeave={() => setHovered(false)}
      >
        <div className="mp-status-banner-content">
          {title ? <div className="mp-status-banner-title">{title}</div> : null}
          {message ? <span className="mp-status-banner-text">{message}</span> : null}
          {children}
        </div>
        {dismissible ? (
          <button
            type="button"
            className="mp-status-banner-close"
            aria-label={t('close')}
            onClick={handleDismiss}
          >
            ×
          </button>
        ) : null}
      </div>
    </div>
  );
}
