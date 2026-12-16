import {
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
import { useTranslation } from 'react-i18next';

import { getStoredAiToken, setStoredAiToken } from '../api/http';
import type { MetaPayload } from '../api/meta';

interface AiAccessControlProps {
  meta: MetaPayload | undefined;
  isLoading?: boolean;
  onTokenChanged: () => void;
}

type AiStatusTone = 'loading' | 'unavailable' | 'on' | 'off';

/** Индикатор режима AI (вкл / выкл / недоступен) и окно ввода токена доступа для устройства. */
export function AiAccessControl({ meta, isLoading = false, onTokenChanged }: AiAccessControlProps) {
  const { t } = useTranslation();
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

  const statusTone: AiStatusTone = loading
    ? 'loading'
    : unavailable
      ? 'unavailable'
      : authorized
        ? 'on'
        : 'off';
  const statusLabel = loading
    ? t('aiStatusLoading')
    : unavailable
      ? t('aiStatusUnavailable')
      : authorized
        ? t('aiStatusOn')
        : t('aiStatusOff');
  const title = loading
    ? t('aiTooltipLoading')
    : unavailable
      ? t('aiTooltipUnavailable')
      : authorized
        ? t('aiTooltipOn')
        : t('aiTooltipOff');

  const pillContent = (
    <>
      <span className={`mp-shell-ai-dot mp-shell-ai-dot--${statusTone}`} aria-hidden="true" />
      <span className="mp-shell-ai-label">AI</span>
    </>
  );

  const ariaLabel = `AI: ${statusLabel} — ${title}`;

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
            <span
              className="mp-shell-ai-pill"
              aria-label={ariaLabel}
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
              {pillContent}
            </span>
          </Popover.Target>
          <Popover.Dropdown>
            <Group gap={6} wrap="nowrap" align="center">
              <span>{title}</span>
              {hintPinned ? (
                <CloseButton size="xs" aria-label={t('aiTooltipClose')} onClick={closeHint} />
              ) : null}
            </Group>
          </Popover.Dropdown>
        </Popover>
      ) : (
        <button
          type="button"
          className="mp-shell-ai-pill mp-shell-ai-pill--interactive"
          onClick={() => {
            setDraft(getStoredAiToken());
            setOpened(true);
          }}
          aria-label={ariaLabel}
          title={title}
        >
          {pillContent}
        </button>
      )}

      {!aiActive ? (
        <Modal
          opened={opened}
          onClose={() => setOpened(false)}
          title={t('aiModalTitle')}
          size="sm"
          centered
        >
          <Stack gap="sm">
            <Text size="sm" c="dimmed">
              {loading
                ? t('aiModalDescLoading')
                : unavailable
                  ? t('aiModalDescUnavailable')
                  : t('aiModalDescOff')}
            </Text>
            {required && hasStored && !authorized ? (
              <Text size="xs" c="red">
                {t('aiModalInvalidToken')}
              </Text>
            ) : null}
            <PasswordInput
              label={t('aiModalTokenLabel')}
              placeholder={t('aiModalTokenPlaceholder')}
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
                {t('aiModalReset')}
              </Button>
              <Button size="xs" onClick={handleSave}>
                {t('aiModalSave')}
              </Button>
            </Group>
          </Stack>
        </Modal>
      ) : null}
    </span>
  );
}
