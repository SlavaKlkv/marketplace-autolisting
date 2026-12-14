import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Button, Group, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

/** Сколько миллисекунд всплывающая панель сохранения держится на экране, прежде чем вернуться на своё место. */
export const SAVE_BAR_ANNOUNCE_MS = 4000;

/** Длительность анимации плавного скрытия всплывающей панели перед переходом на своё место. */
const SAVE_BAR_EXIT_MS = 220;

/** Минимальный запас от края viewport, при котором якорь считается видимым. */
const VIEWPORT_MARGIN_PX = 24;

type SaveBarMode = 'inline' | 'inline-announce' | 'floating' | 'exiting';

export interface CardSaveBarProps {
  visible: boolean;
  busy: boolean;
  loading: boolean;
  onSave: () => void;
  onReset: () => void;
}

function isAnchorInViewport(el: HTMLElement | null): boolean {
  if (!el || typeof window === 'undefined') {
    return true;
  }
  const rect = el.getBoundingClientRect();
  return rect.top <= window.innerHeight - VIEWPORT_MARGIN_PX && rect.bottom >= VIEWPORT_MARGIN_PX;
}

/**
 * Панель кнопок «Сохранить изменения» и «Сбросить».
 * При появлении несохранённых правок, если её обычное место внизу формы вне экрана,
 * временно всплывает у нижнего края экрана (с паузой таймера при наведении/фокусе),
 * а затем возвращается ждать на своё место внизу редактируемых полей.
 */
export function CardSaveBar({ visible, busy, loading, onSave, onReset }: CardSaveBarProps) {
  const { t } = useTranslation();
  const anchorRef = useRef<HTMLDivElement | null>(null);
  const [mode, setMode] = useState<SaveBarMode>('inline');
  const [paused, setPaused] = useState(false);

  // При каждом переходе visible: false -> true решаем, нужно ли всплыть у края экрана
  // или достаточно мягко подсветиться на месте.
  useLayoutEffect(() => {
    if (!visible) {
      setMode('inline');
      setPaused(false);
      return;
    }
    setMode(isAnchorInViewport(anchorRef.current) ? 'inline-announce' : 'floating');
  }, [visible]);

  // Автовозврат всплывающей панели на своё место через SAVE_BAR_ANNOUNCE_MS (с паузой на hover/focus).
  useEffect(() => {
    if (!visible || mode !== 'floating' || paused) {
      return undefined;
    }
    const timer = window.setTimeout(() => {
      setMode('exiting');
    }, SAVE_BAR_ANNOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [visible, mode, paused]);

  // Завершение анимации ухода всплывающей панели -> переход на своё место.
  useEffect(() => {
    if (!visible || mode !== 'exiting') {
      return undefined;
    }
    const timer = window.setTimeout(() => {
      setMode('inline');
    }, SAVE_BAR_EXIT_MS);
    return () => window.clearTimeout(timer);
  }, [visible, mode]);

  // Если пользователь сам доскроллил до обычного места кнопок — сразу «паркуем» панель на месте.
  useEffect(() => {
    if (!visible || (mode !== 'floating' && mode !== 'exiting')) {
      return undefined;
    }
    const checkPosition = () => {
      if (isAnchorInViewport(anchorRef.current)) {
        setMode('inline');
      }
    };
    window.addEventListener('scroll', checkPosition, { passive: true });
    window.addEventListener('resize', checkPosition, { passive: true });
    return () => {
      window.removeEventListener('scroll', checkPosition);
      window.removeEventListener('resize', checkPosition);
    };
  }, [visible, mode]);

  if (!visible) {
    return null;
  }

  return (
    <div ref={anchorRef} className="mp-save-bar-anchor">
      <div
        className="mp-save-bar"
        data-mode={mode}
        onMouseEnter={() => setPaused(true)}
        onMouseLeave={() => setPaused(false)}
        onFocus={() => setPaused(true)}
        onBlur={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
            setPaused(false);
          }
        }}
      >
        <Stack gap={6}>
          <Group gap="xs" wrap="wrap">
            <Button loading={loading} disabled={busy} onClick={onSave}>
              {t('saveChanges')}
            </Button>
            <Button variant="default" disabled={busy} onClick={onReset}>
              {t('resetChanges')}
            </Button>
          </Group>
          <Text size="xs" c="dimmed">
            {t('unsavedChangesHint')}
          </Text>
        </Stack>
      </div>
    </div>
  );
}
