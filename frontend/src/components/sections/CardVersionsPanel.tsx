import { useEffect, useState } from 'react';
import { Badge, Button, Collapse, Group, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import {
  ALL_REGENERATABLE_CARD_FIELDS,
  fetchCardVersions,
  regenerateCard,
  type CardLocaleCode,
  type CardVersion,
  type VersionGuard,
} from '../../api/client';

interface CardVersionsPanelProps {
  cardId: string;
  cardVersion: number;
  guard: VersionGuard;
  locale: CardLocaleCode;
  busy: boolean;
  regeneratingAll?: boolean;
  onRegeneratingAllChange?: (regenerating: boolean) => void;
  onCardAction: (
    action: () => Promise<unknown>,
    successMessage?: string,
  ) => Promise<boolean | void> | void;
}

/** Панель регенерации текста и раскрывающейся истории версий карточки. */
export function CardVersionsPanel({
  cardId,
  cardVersion,
  guard,
  locale,
  busy,
  regeneratingAll: controlledRegeneratingAll,
  onRegeneratingAllChange,
  onCardAction,
}: CardVersionsPanelProps) {
  const { t } = useTranslation();
  const [versionsOpen, setVersionsOpen] = useState(false);
  const [versions, setVersions] = useState<CardVersion[]>([]);
  const [loadingVersions, setLoadingVersions] = useState(false);
  const [localRegeneratingAll, setLocalRegeneratingAll] = useState(false);
  const [regeneratedAll, setRegeneratedAll] = useState(false);
  const regeneratingAll = controlledRegeneratingAll ?? localRegeneratingAll;
  const setRegeneratingAll = (next: boolean) => {
    setLocalRegeneratingAll(next);
    onRegeneratingAllChange?.(next);
  };

  useEffect(() => {
    setRegeneratedAll(false);
  }, [cardId]);

  useEffect(() => {
    if (!regeneratedAll) {
      return undefined;
    }
    const timer = window.setTimeout(() => {
      setRegeneratedAll(false);
    }, 4000);
    return () => window.clearTimeout(timer);
  }, [regeneratedAll]);

  useEffect(() => {
    setVersions([]);
    if (!versionsOpen) {
      return;
    }
    let cancelled = false;
    setLoadingVersions(true);
    void fetchCardVersions(cardId)
      .then((rows) => {
        if (!cancelled) {
          setVersions(rows);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setVersions([]);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingVersions(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [cardId, cardVersion, versionsOpen]);

  return (
    <>
      <Group gap="xs" wrap="wrap" align="center">
        <Button
          size="xs"
          variant="default"
          disabled={busy}
          loading={regeneratingAll}
          onClick={() => {
            setRegeneratedAll(false);
            setRegeneratingAll(true);
            void Promise.resolve(
              onCardAction(async () => {
                await regenerateCard(cardId, {
                  expected_version: guard.version,
                  expected_fingerprint: guard.fingerprint,
                  fields: [...ALL_REGENERATABLE_CARD_FIELDS],
                  locale,
                });
              }),
            )
              .then((ok) => {
                if (ok) {
                  setRegeneratedAll(true);
                }
              })
              .finally(() => setRegeneratingAll(false));
          }}
        >
          {t('regenerateCard')}
        </Button>
        <Button
          size="xs"
          variant="subtle"
          color="gray"
          onClick={(event) => {
            if (versionsOpen) {
              event.currentTarget.blur();
            }
            setVersionsOpen((prev) => !prev);
          }}
        >
          {versionsOpen ? t('cardVersionsHide') : t('cardVersionsShow')}
        </Button>
        {regeneratedAll ? (
          <span className="mp-field-status" role="status" aria-live="polite">
            <span className="mp-field-status-dot" aria-hidden="true" />
            {t('cardRegenerated')}
          </span>
        ) : null}
      </Group>

      <Collapse in={versionsOpen}>
        <Stack gap="xs" className="mp-surface-subtle" p="sm">
          <Text fw={600} size="sm">
            {t('cardVersionsHeading')}
          </Text>
          {loadingVersions ? (
            <Text size="xs" c="dimmed">
              …
            </Text>
          ) : versions.length === 0 ? (
            <Text size="xs" c="dimmed">
              {t('cardVersionsEmpty')}
            </Text>
          ) : (
            versions.map((ver) => (
              <Group
                key={`${ver.from_version ?? 'init'}-${ver.to_version}-${ver.to_fingerprint}`}
                justify="space-between"
                gap="xs"
                wrap="wrap"
              >
                <Group gap="xs">
                  <Badge size="xs" variant="light" color="gray">
                    {ver.from_version !== null ? `v${ver.from_version} → ` : ''}v{ver.to_version}
                  </Badge>
                  <Text size="xs">{ver.change_source}</Text>
                </Group>
                <Text size="xs" c="dimmed" ff="monospace">
                  {ver.to_fingerprint.slice(0, 8)}
                </Text>
              </Group>
            ))
          )}
        </Stack>
      </Collapse>
    </>
  );
}
