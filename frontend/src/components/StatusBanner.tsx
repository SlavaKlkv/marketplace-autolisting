import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

/** Длительность автоскрытия для коротких уведомлений («Сохранено», «Готово» и т.п.). */
export const STATUS_BANNER_SHORT_MS = 4000;

/** Длительность автоскрытия для подробных уведомлений (счётчики версий, изменений и т.п.). */
export const STATUS_BANNER_LONG_MS = 6000;

export interface StatusBannerProps {
  message: string;
  tone?: 'success' | 'error';
  durationMs?: number;
  floating?: boolean;
  onDismiss: () => void;
}

/**
 * Единый статусный баннер с автоскрытием и паузой таймера при наведении курсора.
 */
export function StatusBanner({
  message,
  tone = 'success',
  durationMs = STATUS_BANNER_SHORT_MS,
  floating = false,
  onDismiss,
}: StatusBannerProps) {
  const { t } = useTranslation();
  const [hovered, setHovered] = useState(false);
  const onDismissRef = useRef(onDismiss);

  useEffect(() => {
    onDismissRef.current = onDismiss;
  }, [onDismiss]);

  useEffect(() => {
    if (hovered) {
      return undefined;
    }
    const timer = window.setTimeout(() => {
      onDismissRef.current();
    }, durationMs);
    return () => window.clearTimeout(timer);
  }, [message, durationMs, hovered]);

  return (
    <div
      className="mp-status-banner"
      data-tone={tone}
      data-floating={floating ? 'true' : undefined}
      role={tone === 'error' ? 'alert' : 'status'}
      aria-live={tone === 'error' ? 'assertive' : 'polite'}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      <span className="mp-status-banner-dot" aria-hidden="true" />
      <span className="mp-status-banner-text">{message}</span>
      <button
        type="button"
        className="mp-status-banner-close"
        aria-label={t('close')}
        onClick={onDismiss}
      >
        ×
      </button>
    </div>
  );
}
