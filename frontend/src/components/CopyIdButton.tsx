import { ActionIcon, Tooltip } from '@mantine/core';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

interface CopyIdButtonProps {
  value: string;
  copyLabel?: string;
  copiedLabel?: string;
  size?: 'sm' | 'md';
}

/** Резервное копирование через скрытый textarea для мобильных браузеров и HTTP/WebView. */
function copyWithExecCommand(value: string): boolean {
  if (typeof document === 'undefined') {
    return false;
  }
  const textarea = document.createElement('textarea');
  textarea.value = value;
  textarea.setAttribute('readonly', '');
  textarea.style.position = 'fixed';
  textarea.style.top = '0';
  textarea.style.left = '0';
  textarea.style.opacity = '0';
  textarea.style.fontSize = '16px';
  textarea.style.pointerEvents = 'none';
  document.body.appendChild(textarea);

  try {
    textarea.focus({ preventScroll: true });
    textarea.select();
    textarea.setSelectionRange(0, value.length);
    return document.execCommand('copy');
  } catch {
    return false;
  } finally {
    textarea.remove();
  }
}

async function copyTextToClipboard(value: string): Promise<boolean> {
  if (
    typeof navigator !== 'undefined' &&
    navigator.clipboard &&
    typeof navigator.clipboard.writeText === 'function'
  ) {
    try {
      await navigator.clipboard.writeText(value);
      return true;
    } catch {
      return copyWithExecCommand(value);
    }
  }
  return copyWithExecCommand(value);
}

/** Кнопка копирования идентификатора в буфер обмена без всплытия клика на родительскую карточку. */
export function CopyIdButton({ value, copyLabel, copiedLabel, size = 'md' }: CopyIdButtonProps) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  const handleCopy = () => {
    void copyTextToClipboard(value).then((ok) => {
      if (!ok) {
        return;
      }
      setCopied(true);
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
      timerRef.current = window.setTimeout(() => {
        setCopied(false);
        timerRef.current = null;
      }, 1500);
    });
  };

  const label = copied
    ? (copiedLabel ?? t('adminJobIdCopied'))
    : (copyLabel ?? t('adminCopyJobId'));

  return (
    <Tooltip
      label={label}
      withArrow
      position="top"
      events={{ hover: true, focus: false, touch: false }}
    >
      <ActionIcon
        type="button"
        variant="subtle"
        color={copied ? 'teal' : 'gray'}
        size={size}
        aria-label={label}
        style={{ flexShrink: 0, touchAction: 'manipulation' }}
        onClick={(event) => {
          event.stopPropagation();
          handleCopy();
        }}
        onKeyDown={(event) => {
          if (event.key === 'Enter' || event.key === ' ') {
            event.stopPropagation();
          }
        }}
      >
        {copied ? (
          <svg
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <polyline points="20 6 9 17 4 12" />
          </svg>
        ) : (
          <svg
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <rect x="9" y="9" width="13" height="13" rx="2" ry="2" />
            <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
          </svg>
        )}
      </ActionIcon>
    </Tooltip>
  );
}
