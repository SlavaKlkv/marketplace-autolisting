import { useMantineColorScheme } from '@mantine/core';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

export type ThemeMode = 'dark' | 'light' | 'system';

const STORAGE_KEY = 'mp-theme-mode';

function resolveTheme(mode: ThemeMode): 'dark' | 'light' {
  if (mode !== 'system') {
    return mode;
  }
  if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }
  return 'dark';
}

function readStoredMode(): ThemeMode {
  if (typeof window === 'undefined') {
    return 'system';
  }
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved === 'dark' || saved === 'light' || saved === 'system') {
      return saved;
    }
  } catch {
    // ignore storage errors
  }
  return 'system';
}

function applyThemeToDom(mode: ThemeMode, resolved: 'dark' | 'light') {
  if (typeof document === 'undefined') {
    return;
  }
  const root = document.documentElement;
  root.setAttribute('data-theme-mode', mode);
  root.setAttribute('data-theme', resolved);
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (meta) {
    meta.setAttribute('content', resolved);
  }
}

export function ThemeToggle() {
  const { t } = useTranslation();
  const { setColorScheme } = useMantineColorScheme();
  const [mode, setMode] = useState<ThemeMode>(readStoredMode);

  useEffect(() => {
    const resolved = resolveTheme(mode);
    applyThemeToDom(mode, resolved);
    setColorScheme(resolved);
    try {
      window.localStorage.setItem(STORAGE_KEY, mode);
    } catch {
      // ignore storage errors
    }

    if (mode !== 'system' || typeof window.matchMedia !== 'function') {
      return;
    }
    const media = window.matchMedia('(prefers-color-scheme: dark)');
    const onChange = () => {
      const nextResolved = resolveTheme('system');
      applyThemeToDom('system', nextResolved);
      setColorScheme(nextResolved);
    };
    media.addEventListener('change', onChange);
    return () => media.removeEventListener('change', onChange);
  }, [mode, setColorScheme]);

  const items: { value: ThemeMode; label: string; icon: JSX.Element }[] = [
    {
      value: 'dark',
      label: t('themeDark'),
      icon: (
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M21 12.79A9 9 0 1 1 11.21 3a7 7 0 0 0 9.79 9.79Z"
            stroke="currentColor"
            strokeWidth="1.9"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      ),
    },
    {
      value: 'light',
      label: t('themeLight'),
      icon: (
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <circle cx="12" cy="12" r="4" stroke="currentColor" strokeWidth="1.9" />
          <path
            d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"
            stroke="currentColor"
            strokeWidth="1.9"
            strokeLinecap="round"
          />
        </svg>
      ),
    },
    {
      value: 'system',
      label: t('themeSystem'),
      icon: (
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="1.9" />
          <path d="M12 3a9 9 0 0 0 0 18V3Z" fill="currentColor" />
        </svg>
      ),
    },
  ];

  return (
    <div className="mp-theme-pill" role="group" aria-label={t('themeGroupLabel')}>
      {items.map((item) => (
        <button
          key={item.value}
          type="button"
          className="mp-theme-btn"
          aria-pressed={mode === item.value}
          aria-label={item.label}
          title={item.label}
          onClick={() => setMode(item.value)}
        >
          {item.icon}
        </button>
      ))}
    </div>
  );
}
