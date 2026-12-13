import { Badge, Button, Group, Modal, PasswordInput, Stack, Text, Tooltip } from '@mantine/core';
import { useState } from 'react';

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
        <Tooltip
          label={title}
          withArrow
          position="bottom"
          offset={6}
          events={{ hover: true, focus: true, touch: true }}
          classNames={{ tooltip: 'mp-ai-tooltip', arrow: 'mp-ai-tooltip-arrow' }}
        >
          <Badge
            variant="light"
            color={badgeColor}
            size="sm"
            tt="none"
            className="mp-shell-ai-badge"
            style={{ cursor: 'default', border: 'none' }}
            aria-label={title}
            tabIndex={0}
          >
            {label}
          </Badge>
        </Tooltip>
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
