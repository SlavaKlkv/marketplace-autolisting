import {
  Badge,
  Button,
  CloseButton,
  Group,
  Modal,
  PasswordInput,
  Popover,
  Stack,
  Text,
} from '@mantine/core';
import { useEffect, useRef, useState } from 'react';

import { getStoredAiToken, setStoredAiToken } from '../api/http';
import type { MetaPayload } from '../api/meta';

interface AiAccessControlProps {
  meta: MetaPayload | undefined;
  isLoading?: boolean;
  onTokenChanged: () => void;
}

/** Индикатор режима AI (AI включён / Базовый режим / Недоступен) и окно ввода токена доступа для устройства. */
export function AiAccessControl({ meta, isLoading = false, onTokenChanged }: AiAccessControlProps) {
  const [opened, setOpened] = useState(false);
  const [draft, setDraft] = useState(() => getStoredAiToken());
  const [hintHovered, setHintHovered] = useState(false);
  const [hintPinned, setHintPinned] = useState(false);
  const hintTimerRef = useRef<number | null>(null);

  const clearHintTimer = () => {
    if (hintTimerRef.current !== null) {
      window.clearTimeout(hintTimerRef.current);
      hintTimerRef.current = null;
    }
  };

  useEffect(() => clearHintTimer, []);

  const openHintOnTap = () => {
    clearHintTimer();
    setHintPinned(true);
    hintTimerRef.current = window.setTimeout(() => {
      setHintPinned(false);
      setHintHovered(false);
      hintTimerRef.current = null;
    }, 5000);
  };

  const closeHint = () => {
    clearHintTimer();
    setHintPinned(false);
    setHintHovered(false);
  };

  // Бейдж всегда в шапке: без meta (загрузка / API недоступен) не прячем его.
  const metaReady = Boolean(meta);
  const loading = !metaReady && isLoading;
  const unavailable = !metaReady && !loading;
  const required = Boolean(meta?.ai_access_required);
  const authorized = meta ? meta.ai_access_authorized !== false : true;
  const aiActive = metaReady && authorized;
  const hasStored = Boolean(getStoredAiToken());

  const handleSave = () => {
    setStoredAiToken(draft);
    onTokenChanged();
    setOpened(false);
  };

  const handleClear = () => {
    setDraft('');
    setStoredAiToken('');
    onTokenChanged();
    setOpened(false);
  };

  const badgeColor = loading ? 'gray' : unavailable ? 'red' : authorized ? 'teal' : 'yellow';
  const label = loading
    ? 'AI: …'
    : unavailable
      ? 'AI: недоступен'
      : authorized
        ? 'AI: вкл'
        : 'Без AI';
  const title = loading
    ? 'Статус AI загружается…'
    : unavailable
      ? 'Не удалось получить статус AI с сервера'
      : authorized
        ? 'Облачные AI-модели активны'
        : 'Базовый режим без облачных AI-моделей';

  return (
    <span className="mp-shell-ai">
      {aiActive ? (
        <Popover
          opened={hintHovered || hintPinned}
          onChange={(nextOpened) => {
            if (!nextOpened) {
              closeHint();
            }
          }}
          withArrow
          position="bottom"
          offset={6}
          classNames={{ dropdown: 'mp-ai-tooltip', arrow: 'mp-ai-tooltip-arrow' }}
        >
          <Popover.Target>
            <Badge
              variant="light"
              color={badgeColor}
              size="sm"
              tt="none"
              className="mp-shell-ai-badge"
              style={{ cursor: 'default', border: 'none' }}
              aria-label={title}
              tabIndex={0}
              onPointerEnter={(event) => {
                if (event.pointerType === 'mouse') {
                  setHintHovered(true);
                }
              }}
              onPointerLeave={(event) => {
                if (event.pointerType === 'mouse') {
                  setHintHovered(false);
                }
              }}
              onClick={openHintOnTap}
            >
              {label}
            </Badge>
          </Popover.Target>
          <Popover.Dropdown>
            <Group gap={6} wrap="nowrap" align="center">
              <span>{title}</span>
              <CloseButton size="xs" aria-label="Закрыть подсказку" onClick={closeHint} />
            </Group>
          </Popover.Dropdown>
        </Popover>
      ) : (
        <Badge
          component="button"
          type="button"
          variant="light"
          color={badgeColor}
          size="sm"
          tt="none"
          className="mp-shell-ai-badge"
          style={{ cursor: 'pointer', border: 'none' }}
          onClick={() => {
            setDraft(getStoredAiToken());
            setOpened(true);
          }}
          title={title}
        >
          {label}
        </Badge>
      )}

      {!aiActive ? (
        <Modal
          opened={opened}
          onClose={() => setOpened(false)}
          title="Доступ к AI-моделям"
          size="sm"
          centered
        >
          <Stack gap="sm">
            <Text size="sm" c="dimmed">
              {loading
                ? 'Получаем статус AI с сервера… Токен можно сохранить уже сейчас.'
                : unavailable
                  ? 'Не удалось получить статус AI с сервера. Токен всё равно можно сохранить — он применится после восстановления связи.'
                  : 'Сейчас работает базовый режим (нативный парсер, OCR и детерминированная генерация без облачных AI). Введите токен доступа, чтобы включить AI-модели.'}
            </Text>
            {required && hasStored && !authorized ? (
              <Text size="xs" c="red">
                Сохранённый токен не подошёл. Проверьте значение и сохраните снова.
              </Text>
            ) : null}
            <PasswordInput
              label="Токен доступа"
              placeholder="Введите AI_ACCESS_TOKEN"
              value={draft}
              onChange={(event) => setDraft(event.currentTarget.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') {
                  handleSave();
                }
              }}
            />
            <Group justify="space-between" mt="xs">
              <Button
                variant="subtle"
                color="gray"
                size="xs"
                onClick={handleClear}
                disabled={!hasStored}
              >
                Сбросить
              </Button>
              <Button size="xs" onClick={handleSave}>
                Сохранить
              </Button>
            </Group>
          </Stack>
        </Modal>
      ) : null}
    </span>
  );
}
