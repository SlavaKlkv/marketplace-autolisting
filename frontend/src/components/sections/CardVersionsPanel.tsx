import { useCallback, useEffect, useMemo, useState } from 'react';
import { Badge, Button, Collapse, Group, Loader, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import {
  ALL_REGENERATABLE_CARD_FIELDS,
  fetchCard,
  fetchCardVersions,
  regenerateCard,
  restoreCardVersion,
  type CardDetail,
  type CardLocaleCode,
  type CardVersion,
  type VersionGuard,
} from '../../api/client';
import {
  buildVersionFieldDiffs,
  EDITABLE_VERSION_FIELDS,
  formatChangeSource,
  formatVersionDate,
} from './cardVersionFields';

const INITIAL_VISIBLE_VERSIONS = 5;
const MAX_VERSION_HISTORY = 20;

interface CardVersionsPanelProps {
  cardId: string;
  cardVersion: number;
  cardDetail?: CardDetail;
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

/** Панель регенерации текста и интерактивной истории версий карточки с подстановкой полей и курсов. */
export function CardVersionsPanel({
  cardId,
  cardVersion,
  cardDetail,
  guard,
  locale,
  busy,
  regeneratingAll: controlledRegeneratingAll,
  onRegeneratingAllChange,
  onCardAction,
}: CardVersionsPanelProps) {
  const { t, i18n } = useTranslation();
  const [versionsOpen, setVersionsOpen] = useState(false);
  const [versions, setVersions] = useState<CardVersion[]>([]);
  const [loadingVersions, setLoadingVersions] = useState(false);
  const [visibleCount, setVisibleCount] = useState(INITIAL_VISIBLE_VERSIONS);
  const [expandedVersions, setExpandedVersions] = useState<Record<number, boolean>>({});
  const [versionDetails, setVersionDetails] = useState<Record<number, CardDetail>>({});
  const [loadingDetailVersions, setLoadingDetailVersions] = useState<Record<number, boolean>>({});
  const [detailErrors, setDetailErrors] = useState<Record<number, boolean>>({});
  const [restoringKey, setRestoringKey] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [localRegeneratingAll, setLocalRegeneratingAll] = useState(false);
  const [regeneratedAll, setRegeneratedAll] = useState(false);

  const regeneratingAll = controlledRegeneratingAll ?? localRegeneratingAll;
  const setRegeneratingAll = (next: boolean) => {
    setLocalRegeneratingAll(next);
    onRegeneratingAllChange?.(next);
  };

  useEffect(() => {
    setRegeneratedAll(false);
    setExpandedVersions({});
    setVersionDetails({});
    setLoadingDetailVersions({});
    setDetailErrors({});
    setVisibleCount(INITIAL_VISIBLE_VERSIONS);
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

  /** Новые версии отображаются сверху для быстрого доступа. */
  const orderedVersions = useMemo(
    () => [...versions].sort((a, b) => b.to_version - a.to_version),
    [versions],
  );

  const visibleVersions = useMemo(
    () => orderedVersions.slice(0, visibleCount),
    [orderedVersions, visibleCount],
  );

  const remainingCount = Math.max(0, orderedVersions.length - visibleVersions.length);
  const latestVersion = Math.max(cardVersion, orderedVersions[0]?.to_version ?? cardVersion);

  const handleCopyField = (key: string, text: string) => {
    if (!text) {
      return;
    }
    const done = () => {
      setCopiedKey(key);
      window.setTimeout(() => {
        setCopiedKey((current) => (current === key ? null : current));
      }, 1500);
    };
    if (navigator.clipboard?.writeText) {
      void navigator.clipboard.writeText(text).then(done).catch(done);
    } else {
      done();
    }
  };

  const loadVersionDetail = useCallback(
    async (verNumber: number) => {
      if (cardDetail && verNumber === cardDetail.version) {
        setVersionDetails((prev) => ({ ...prev, [verNumber]: cardDetail }));
        return;
      }
      if (versionDetails[verNumber] || loadingDetailVersions[verNumber]) {
        return;
      }
      setLoadingDetailVersions((prev) => ({ ...prev, [verNumber]: true }));
      setDetailErrors((prev) => ({ ...prev, [verNumber]: false }));
      try {
        const detail = await fetchCard(cardId, verNumber);
        setVersionDetails((prev) => ({ ...prev, [verNumber]: detail }));
      } catch {
        setDetailErrors((prev) => ({ ...prev, [verNumber]: true }));
      } finally {
        setLoadingDetailVersions((prev) => ({ ...prev, [verNumber]: false }));
      }
    },
    [cardDetail, cardId, loadingDetailVersions, versionDetails],
  );

  const toggleVersionRow = (verNumber: number) => {
    setExpandedVersions((prev) => {
      const nextOpen = !prev[verNumber];
      if (nextOpen) {
        void loadVersionDetail(verNumber);
      }
      return { ...prev, [verNumber]: nextOpen };
    });
  };

  const allVisibleExpanded =
    visibleVersions.length > 0 &&
    visibleVersions.every((ver) => Boolean(expandedVersions[ver.to_version]));

  const handleToggleExpandAll = () => {
    if (allVisibleExpanded) {
      setExpandedVersions({});
      return;
    }
    const nextMap: Record<number, boolean> = {};
    for (const ver of visibleVersions) {
      nextMap[ver.to_version] = true;
      void loadVersionDetail(ver.to_version);
    }
    setExpandedVersions(nextMap);
  };

  const handleRestore = (sourceVersion: number, fields?: string[]) => {
    const key =
      fields && fields.length > 0 ? `${sourceVersion}:${fields.join(',')}` : `${sourceVersion}:all`;
    setRestoringKey(key);
    const successMessage =
      fields && fields.length > 0
        ? t('cardVersionsFieldRestored', { version: sourceVersion })
        : t('cardVersionsRestored', { version: sourceVersion });
    void Promise.resolve(
      onCardAction(async () => {
        await restoreCardVersion(cardId, sourceVersion, {
          expected_version: guard.version,
          expected_fingerprint: guard.fingerprint,
          ...(fields && fields.length > 0 ? { fields, locale } : {}),
        });
      }, successMessage),
    ).finally(() => setRestoringKey(null));
  };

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
        <Stack gap="xs" className="mp-surface-subtle mp-versions-panel" p="sm">
          <Group justify="space-between" align="center" gap="xs" wrap="wrap">
            <Group gap="xs" align="center" wrap="wrap">
              <Text fw={600} size="sm">
                {t('cardVersionsHeading')}
              </Text>
              <Text size="xs" c="dimmed">
                {t('cardVersionsLimitHint', { max: MAX_VERSION_HISTORY })}
              </Text>
            </Group>
            {visibleVersions.length > 0 ? (
              <Button
                size="compact-xs"
                variant="subtle"
                color="gray"
                onClick={handleToggleExpandAll}
              >
                {allVisibleExpanded ? t('cardVersionsCollapseAll') : t('cardVersionsExpandAll')}
              </Button>
            ) : null}
          </Group>

          {loadingVersions ? (
            <Group gap="xs" py="xs">
              <Loader size="xs" />
              <Text size="xs" c="dimmed">
                …
              </Text>
            </Group>
          ) : orderedVersions.length === 0 ? (
            <Text size="xs" c="dimmed">
              {t('cardVersionsEmpty')}
            </Text>
          ) : (
            <div className="mp-versions-scroll">
              <Stack gap="xs">
                {visibleVersions.map((ver) => {
                  const isCurrent = ver.to_version === latestVersion;
                  const isFxOnly = ver.change_source === 'FX_CHANGE';
                  const isExpanded = Boolean(expandedVersions[ver.to_version]);
                  const detail =
                    isCurrent && cardDetail ? cardDetail : versionDetails[ver.to_version];
                  const isLoadingDetail = Boolean(loadingDetailVersions[ver.to_version]);
                  const hasDetailError = Boolean(detailErrors[ver.to_version]);
                  const diffs =
                    detail && cardDetail
                      ? buildVersionFieldDiffs(detail, cardDetail, locale, t)
                      : [];
                  const editableChangedFields = diffs
                    .filter(
                      (field) =>
                        field.isDifferent &&
                        (EDITABLE_VERSION_FIELDS as readonly string[]).includes(field.key),
                    )
                    .map((field) => field.key);
                  const createdLabel = formatVersionDate(ver.created_at, i18n.language);

                  return (
                    <div
                      key={`${ver.from_version ?? 'init'}-${ver.to_version}-${ver.to_fingerprint}`}
                      className="mp-version-item"
                      data-current={isCurrent ? 'true' : undefined}
                    >
                      <button
                        type="button"
                        className="mp-version-row-toggle"
                        aria-expanded={isExpanded}
                        onClick={() => toggleVersionRow(ver.to_version)}
                      >
                        <div className="mp-version-row-main">
                          <Badge size="xs" variant="light" color="gray">
                            {ver.from_version !== null ? `v${ver.from_version} → ` : ''}v
                            {ver.to_version}
                          </Badge>
                          <Text size="xs" fw={500} className="mp-version-source">
                            {formatChangeSource(ver.change_source, t)}
                          </Text>
                          {isCurrent ? (
                            <Badge size="xs" variant="outline" color="gray">
                              {t('cardVersionsCurrent')}
                            </Badge>
                          ) : null}
                        </div>
                        <div className="mp-version-row-meta">
                          {createdLabel ? (
                            <Text size="xs" c="dimmed" className="mp-version-date">
                              {createdLabel}
                            </Text>
                          ) : null}
                          <Text size="xs" c="dimmed" ff="monospace">
                            {ver.to_fingerprint.slice(0, 8)}
                          </Text>
                          <span
                            className="mp-version-chevron"
                            data-expanded={isExpanded ? 'true' : undefined}
                            aria-hidden="true"
                          >
                            <svg
                              width="14"
                              height="14"
                              viewBox="0 0 16 16"
                              fill="none"
                              xmlns="http://www.w3.org/2000/svg"
                            >
                              <path
                                d="M6 3.5L10.5 8L6 12.5"
                                stroke="currentColor"
                                strokeWidth="1.8"
                                strokeLinecap="round"
                                strokeLinejoin="round"
                              />
                            </svg>
                          </span>
                        </div>
                      </button>

                      <Collapse in={isExpanded}>
                        <div className="mp-version-details">
                          {!isCurrent ? (
                            <Group justify="flex-end" gap="xs" wrap="wrap" mb="xs">
                              {isFxOnly ? (
                                <Button
                                  size="compact-xs"
                                  variant="default"
                                  disabled={busy || restoringKey !== null}
                                  loading={restoringKey === `${ver.to_version}:fx`}
                                  onClick={() => handleRestore(ver.to_version, ['fx'])}
                                >
                                  {t('cardVersionsRestoreFx')}
                                </Button>
                              ) : (
                                <>
                                  {editableChangedFields.length > 0 ? (
                                    <Button
                                      size="compact-xs"
                                      variant="light"
                                      disabled={busy || restoringKey !== null}
                                      loading={
                                        restoringKey ===
                                        `${ver.to_version}:${editableChangedFields.join(',')}`
                                      }
                                      onClick={() =>
                                        handleRestore(ver.to_version, editableChangedFields)
                                      }
                                    >
                                      {t('cardVersionsRestoreEditable')}
                                    </Button>
                                  ) : null}
                                  <Button
                                    size="compact-xs"
                                    variant="default"
                                    disabled={busy || restoringKey !== null}
                                    loading={restoringKey === `${ver.to_version}:all`}
                                    onClick={() => handleRestore(ver.to_version)}
                                  >
                                    {t('cardVersionsRestoreAll')}
                                  </Button>
                                </>
                              )}
                            </Group>
                          ) : null}

                          {isLoadingDetail ? (
                            <Group gap="xs" py="xs">
                              <Loader size="xs" />
                              <Text size="xs" c="dimmed">
                                …
                              </Text>
                            </Group>
                          ) : hasDetailError ? (
                            <Text size="xs" c="red">
                              {t('cardVersionsLoadError')}
                            </Text>
                          ) : diffs.length === 0 ? (
                            <Text size="xs" c="dimmed">
                              {t('cardVersionsEmptyValue')}
                            </Text>
                          ) : (
                            <Stack gap={6}>
                              {diffs.map((field) => {
                                const fieldRestoreKey = `${ver.to_version}:${field.key}`;
                                return (
                                  <div
                                    key={field.key}
                                    className="mp-version-field-card"
                                    data-changed={field.isDifferent ? 'true' : undefined}
                                  >
                                    <div className="mp-version-field-head">
                                      <Group gap={6} wrap="wrap" align="center">
                                        <Text size="xs" fw={600}>
                                          {field.label}
                                        </Text>
                                        {!isCurrent ? (
                                          <Badge
                                            size="xs"
                                            variant="light"
                                            color={field.isDifferent ? 'blue' : 'gray'}
                                          >
                                            {field.isDifferent
                                              ? t('cardVersionsChangedBadge')
                                              : t('cardVersionsSameAsCurrent')}
                                          </Badge>
                                        ) : null}
                                      </Group>
                                      <Group gap={4} wrap="wrap" align="center">
                                        {field.versionValue ? (
                                          <Button
                                            size="compact-xs"
                                            variant="subtle"
                                            color="gray"
                                            onClick={() =>
                                              handleCopyField(
                                                `${ver.to_version}:${field.key}`,
                                                field.versionValue,
                                              )
                                            }
                                          >
                                            {copiedKey === `${ver.to_version}:${field.key}`
                                              ? t('cardVersionsCopied')
                                              : t('cardVersionsCopyField')}
                                          </Button>
                                        ) : null}
                                        {!isCurrent && field.isDifferent ? (
                                          <Button
                                            size="compact-xs"
                                            variant="light"
                                            disabled={busy || restoringKey !== null}
                                            loading={restoringKey === fieldRestoreKey}
                                            onClick={() =>
                                              handleRestore(ver.to_version, [field.key])
                                            }
                                          >
                                            {t('cardVersionsRestoreField')}
                                          </Button>
                                        ) : null}
                                      </Group>
                                    </div>

                                    {!isCurrent && field.isDifferent ? (
                                      <div className="mp-version-compare">
                                        <div className="mp-version-compare-col">
                                          <Text size="xs" c="dimmed" fw={500}>
                                            {t('cardVersionsValueInVersion')}
                                          </Text>
                                          <Text size="xs" className="mp-version-value">
                                            {field.versionValue || t('cardVersionsEmptyValue')}
                                          </Text>
                                        </div>
                                        <div className="mp-version-compare-col">
                                          <Text size="xs" c="dimmed" fw={500}>
                                            {t('cardVersionsValueCurrent')}
                                          </Text>
                                          <Text size="xs" c="dimmed" className="mp-version-value">
                                            {field.currentValue || t('cardVersionsEmptyValue')}
                                          </Text>
                                        </div>
                                      </div>
                                    ) : (
                                      <Text size="xs" className="mp-version-value">
                                        {field.versionValue || t('cardVersionsEmptyValue')}
                                      </Text>
                                    )}
                                  </div>
                                );
                              })}
                            </Stack>
                          )}
                        </div>
                      </Collapse>
                    </div>
                  );
                })}
              </Stack>
            </div>
          )}

          {remainingCount > 0 ? (
            <Group justify="center" pt={4}>
              <Button
                size="compact-xs"
                variant="subtle"
                color="gray"
                onClick={() => setVisibleCount((prev) => prev + INITIAL_VISIBLE_VERSIONS)}
              >
                {t('cardVersionsShowMore', { count: remainingCount })}
              </Button>
            </Group>
          ) : orderedVersions.length > INITIAL_VISIBLE_VERSIONS ? (
            <Group justify="center" pt={4}>
              <Button
                size="compact-xs"
                variant="subtle"
                color="gray"
                onClick={() => setVisibleCount(INITIAL_VISIBLE_VERSIONS)}
              >
                {t('cardVersionsShowLess')}
              </Button>
            </Group>
          ) : null}
        </Stack>
      </Collapse>
    </>
  );
}
