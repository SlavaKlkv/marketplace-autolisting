import { Badge, Button, Collapse, Group, Loader, Stack, Text } from '@mantine/core';
import type { TFunction } from 'i18next';

import type { CardDetail, CardLocaleCode, CardVersion } from '../../../api/client';
import { CopyIdButton } from '../../CopyIdButton';
import {
  buildVersionFieldDiffs,
  EDITABLE_VERSION_FIELDS,
  formatChangeSource,
  formatVersionDate,
  type VersionFieldDiff,
} from '../cardVersionFields';

interface CardVersionRowProps {
  ver: CardVersion;
  t: TFunction;
  language: string;
  locale: CardLocaleCode;
  busy: boolean;
  cardDetail?: CardDetail;
  isFxOnly: boolean;
  isCurrent: boolean;
  classVer: { prev: number | null; next: number } | undefined;
  isExpanded: boolean;
  detail: CardDetail | undefined;
  isLoadingDetail: boolean;
  hasDetailError: boolean;
  restoringKey: string | null;
  onToggle: () => void;
  onRestore: (sourceVersion: number, fields?: string[]) => void;
}

export function CardVersionRow({
  ver,
  t,
  language,
  locale,
  busy,
  cardDetail,
  isFxOnly,
  isCurrent,
  classVer,
  isExpanded,
  detail,
  isLoadingDetail,
  hasDetailError,
  restoringKey,
  onToggle,
  onRestore,
}: CardVersionRowProps) {
  const allDiffs =
    detail && cardDetail ? buildVersionFieldDiffs(detail, cardDetail, locale, t) : [];
  const diffs: VersionFieldDiff[] = isFxOnly
    ? allDiffs.filter((field) => field.key === 'fx')
    : allDiffs.filter((field) => field.key !== 'fx');
  const editableChangedFields = diffs
    .filter(
      (field) =>
        field.isDifferent && (EDITABLE_VERSION_FIELDS as readonly string[]).includes(field.key),
    )
    .map((field) => field.key);
  const createdLabel = formatVersionDate(ver.created_at, language);

  return (
    <div className="mp-version-item" data-current={isCurrent ? 'true' : undefined}>
      <button
        type="button"
        className="mp-version-row-toggle"
        aria-expanded={isExpanded}
        onClick={(event) => {
          event.currentTarget.blur();
          onToggle();
        }}
      >
        <div className="mp-version-row-content">
          <div className="mp-version-row-main">
            <Badge size="xs" variant="light" color="gray">
              {classVer && classVer.prev !== null ? `v${classVer.prev} → ` : ''}v
              {classVer ? classVer.next : ver.to_version}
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
          </div>
        </div>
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
                  onClick={() => onRestore(ver.to_version, ['fx'])}
                >
                  {t('cardVersionsRestoreFx')}
                </Button>
              ) : editableChangedFields.length > 0 ? (
                <Button
                  size="compact-xs"
                  variant="default"
                  disabled={busy || restoringKey !== null}
                  loading={restoringKey === `${ver.to_version}:${editableChangedFields.join(',')}`}
                  onClick={() => onRestore(ver.to_version, editableChangedFields)}
                >
                  {t('cardVersionsRestoreEditable')}
                </Button>
              ) : null}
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
                          <CopyIdButton
                            value={field.versionValue}
                            copyLabel={t('cardVersionsCopyField')}
                            copiedLabel={t('cardVersionsCopied')}
                            size="sm"
                          />
                        ) : null}
                        {!isCurrent && field.isDifferent ? (
                          <Button
                            size="compact-xs"
                            variant="light"
                            disabled={busy || restoringKey !== null}
                            loading={restoringKey === fieldRestoreKey}
                            onClick={() => onRestore(ver.to_version, [field.key])}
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
}
