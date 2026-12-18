import {
  Anchor,
  Badge,
  Button,
  CloseButton,
  Collapse,
  Group,
  Stack,
  Text,
  TextInput,
  Textarea,
  Title,
} from '@mantine/core';
import { useCallback, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { isTelegramEnvironment } from '../../adapters/telegram';
import type { SystemLimits } from '../../api/client';
import { useFileDropzone } from '../../hooks/useFileDropzone';
import { RECENT_FROM_CHAT_LABEL, type RecentUploadEntry } from '../../hooks/useJobWorkspace';
import { useListPagination } from '../../hooks/useListPagination';
import { isSupportedSourceFormat, sourceFormatsAcceptAttribute } from '../../utils/sourceFormats';
import {
  formatLimitGiB,
  maxFileSizeBytes,
  maxTaskSizeBytes,
  totalFilesSize,
} from '../../utils/uploadLimits';
import { ListPagination } from '../ListPagination';
import { STATUS_BANNER_EXTENDED_MS, StatusBanner } from '../StatusBanner';
import { TruncatedText } from '../TruncatedText';

const FILES_PER_PAGE = 5;
const RECENT_UPLOADS_PER_PAGE = 5;

interface MiniAppUploadSectionProps {
  formats: string[];
  limits: SystemLimits;
  files: File[];
  onFilesChange: (files: File[]) => void;
  instructions: string;
  onInstructionsChange: (value: string) => void;
  busy: boolean;
  /** Идёт именно загрузка файлов — спиннер показывает только кнопка «Загрузить». */
  uploading?: boolean;
  /** Идёт именно загрузка задачи по коду — спиннер показывает только соответствующая кнопка. */
  loadingJob?: boolean;
  onSubmit: () => void;
  /** Прерывает текущую загрузку файлов по кнопке «Отменить загрузку». */
  onCancelUpload?: () => void;
  recentUploads: RecentUploadEntry[];
  onOpenRecent: (jobId: string) => void;
  jobInput: string;
  onJobInputChange: (value: string) => void;
  onLoadJob: () => void;
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function fileExtension(name: string): string {
  const parts = name.split('.');
  return parts.length > 1 ? parts[parts.length - 1].toUpperCase() : 'FILE';
}

function fileKey(file: File, index: number): string {
  return `${file.name}-${file.size}-${file.lastModified}-${index}`;
}

/** Идентичность для защиты от дублей в списке: имя (без регистра) + размер. */
function fileIdentity(file: File): string {
  return `${file.name.toLowerCase()}\0${file.size}`;
}

export function MiniAppUploadSection({
  formats,
  limits,
  files,
  onFilesChange,
  instructions,
  onInstructionsChange,
  busy,
  uploading = false,
  loadingJob = false,
  onSubmit,
  onCancelUpload,
  recentUploads,
  onOpenRecent,
  jobInput,
  onJobInputChange,
  onLoadJob,
}: MiniAppUploadSectionProps) {
  const { t, i18n } = useTranslation();
  // В клиенте Telegram лимиты — лимиты бота (загрузка из чата), в обычном браузере — лимиты веб-загрузки.
  const inTelegram = isTelegramEnvironment();
  const [rejectedFiles, setRejectedFiles] = useState<string[]>([]);
  const [duplicateFiles, setDuplicateFiles] = useState<string[]>([]);
  // Файлы, отклонённые на этапе выбора из-за лимита: остаются в списке уведомления,
  // чтобы по клику на файл показать сообщение с отсылкой к Mini App.
  const [oversizeFiles, setOversizeFiles] = useState<File[]>([]);
  // Выбранный для показа файл: последний клик, иначе первый из отклонённых.
  const [selectedOversizeFile, setSelectedOversizeFile] = useState<File | null>(null);
  // Причина отказа по суммарному лимиту (а не по лимиту одного файла).
  const [oversizeIsTotal, setOversizeIsTotal] = useState(false);
  const [showInstructions, setShowInstructions] = useState(Boolean(instructions.trim()));
  const [showOpenByCode, setShowOpenByCode] = useState(false);
  const filesPagination = useListPagination(files, FILES_PER_PAGE);
  const recentPagination = useListPagination(recentUploads, RECENT_UPLOADS_PER_PAGE);
  const acceptAttr = sourceFormatsAcceptAttribute(formats);
  // Пока список пуст — зона загрузки развёрнута; как только появился хотя бы один файл,
  // она сворачивается в компактную полосу «Добавить ещё файлы».
  const hasFiles = files.length > 0;
  const maxFileBytes = maxFileSizeBytes(limits);
  const maxTaskBytes = maxTaskSizeBytes(limits);
  // Актуальный список без stale closure: быстрые повторные add не видят устаревший `files`.
  const filesRef = useRef(files);
  filesRef.current = files;

  const appendFiles = useCallback(
    (incoming: File[]) => {
      if (incoming.length === 0) {
        return;
      }
      // Фильтр по расширению нужен для drag-and-drop: `accept` действует только на file picker.
      const supported = incoming.filter((file) => isSupportedSourceFormat(file, formats));
      const rejected = incoming.filter((file) => !isSupportedSourceFormat(file, formats));
      if (rejected.length > 0) {
        setRejectedFiles((current) => [...current, ...rejected.map((file) => file.name)]);
      }

      // Лимит на файл проверяем сразу при выборе: файл сверх лимита не ждём в аплоаде.
      const withinFileLimit = supported.filter((file) => file.size <= maxFileBytes);
      const tooLarge = supported.filter((file) => file.size > maxFileBytes);
      if (tooLarge.length > 0) {
        setOversizeFiles((current) => [...current, ...tooLarge]);
        setSelectedOversizeFile(null);
        setOversizeIsTotal(false);
      }

      const current = filesRef.current;
      const known = new Set(current.map(fileIdentity));
      const uniqueAccepted: File[] = [];
      const duplicates: string[] = [];
      for (const file of withinFileLimit) {
        const identity = fileIdentity(file);
        if (known.has(identity)) {
          duplicates.push(file.name);
          continue;
        }
        known.add(identity);
        uniqueAccepted.push(file);
      }
      if (duplicates.length > 0) {
        setDuplicateFiles((currentDuplicates) => [...currentDuplicates, ...duplicates]);
      }

      // Суммарный лимит задачи проверяем при загрузке: в список попадают только те файлы,
      // что влезают целиком, чтобы не создавать задачу с заведомо превышенным составом.
      const accepted: File[] = [];
      const overTotal: File[] = [];
      let runningTotal = totalFilesSize(current);
      for (const file of uniqueAccepted) {
        if (runningTotal + file.size > maxTaskBytes) {
          overTotal.push(file);
          continue;
        }
        runningTotal += file.size;
        accepted.push(file);
      }
      if (overTotal.length > 0) {
        setOversizeFiles((existing) => [...existing, ...overTotal]);
        setSelectedOversizeFile(null);
        setOversizeIsTotal(true);
      }
      if (accepted.length > 0) {
        const next = [...current, ...accepted];
        filesRef.current = next;
        onFilesChange(next);
      }
    },
    [formats, maxFileBytes, maxTaskBytes, onFilesChange],
  );

  const {
    fileInputRef,
    dragging,
    openPicker,
    handleInputChange,
    handleDrop,
    handleDragOver,
    handleDragLeave,
    handleActivatorKeyDown: handleDropzoneKeyDown,
  } = useFileDropzone({ busy, onFiles: appendFiles });

  const removeFile = (index: number) => {
    onFilesChange(files.filter((_, fileIndex) => fileIndex !== index));
  };

  const clearFiles = () => {
    onFilesChange([]);
    setRejectedFiles([]);
    setDuplicateFiles([]);
    setOversizeFiles([]);
  };

  const totalOverLimit = totalFilesSize(files) > maxTaskBytes;

  // Клик по файлу из уведомления объясняет, почему он не добавлен: в Telegram — со ссылкой
  // на загрузку через Mini App/в обход чата, в браузере — в пределах лимита веб-загрузки.
  const describeFileNotice = (file: File): string | null => {
    if (file.size > maxFileBytes) {
      return t(inTelegram ? 'uploadTooLargeFileNoticeBot' : 'uploadTooLargeFileNotice', {
        name: file.name,
        size: formatFileSize(file.size),
        maxFileSize: limits.max_file_size_mib,
      });
    }
    return t(inTelegram ? 'uploadTotalTooLargeTitleBot' : 'uploadTotalTooLargeTitle', {
      maxTaskSize: formatLimitGiB(limits.max_task_size_gib, i18n.language),
    });
  };

  const shownOversizeFile = selectedOversizeFile ?? oversizeFiles[0] ?? null;
  const oversizeFileIsOverLimit =
    shownOversizeFile !== null && shownOversizeFile.size > maxFileBytes && !oversizeIsTotal;
  const fileNotice =
    oversizeFileIsOverLimit && shownOversizeFile ? describeFileNotice(shownOversizeFile) : null;

  return (
    <Stack gap="md">
      <div
        className="mp-upload-layout"
        data-has-recent={recentUploads.length > 0 ? 'true' : 'false'}
      >
        <div className="mp-surface" style={{ padding: '22px 24px' }}>
          <Stack gap="md">
            <div>
              <Title order={2} size="h3">
                {t('miniAppHeading')}
              </Title>
              <Text size="sm" c="dimmed" mt={4}>
                {t('miniAppDescription')}
              </Text>
            </div>

            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept={acceptAttr || undefined}
              onChange={handleInputChange}
              disabled={busy}
              aria-label={t('uploadFilesLabel')}
              style={{ display: 'none' }}
            />

            <div
              className="mp-dropzone"
              role="button"
              tabIndex={busy ? -1 : 0}
              data-compact={hasFiles ? 'true' : 'false'}
              data-dragging={dragging ? 'true' : 'false'}
              onClick={openPicker}
              onKeyDown={handleDropzoneKeyDown}
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onDrop={handleDrop}
              aria-label={t('dropzoneAction')}
            >
              <svg
                className="mp-dropzone-icon"
                width="28"
                height="28"
                viewBox="0 0 24 24"
                fill="none"
                aria-hidden="true"
              >
                <path
                  d="M12 16V4m0 0-4 4m4-4 4 4"
                  stroke="currentColor"
                  strokeWidth="1.75"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
                <path
                  d="M4 17v1a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-1"
                  stroke="currentColor"
                  strokeWidth="1.75"
                  strokeLinecap="round"
                />
              </svg>
              {hasFiles ? (
                <Text fw={600} size="sm" className="mp-dropzone-compact-label">
                  {t('dropzoneCompact')}
                </Text>
              ) : (
                <>
                  <Text fw={600} size="sm">
                    {t('dropzoneTitle')}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {t('dropzoneHint')}
                  </Text>
                  <Button
                    size="xs"
                    variant="default"
                    mt={4}
                    type="button"
                    disabled={busy}
                    onClick={(event) => {
                      event.stopPropagation();
                      openPicker();
                    }}
                  >
                    {t('dropzoneAction')}
                  </Button>
                </>
              )}
            </div>

            <Stack gap={4}>
              <Text size="xs" c="dimmed">
                {t('formatsLine', { formats: formats.join(', ') })}
              </Text>
              <Text size="xs" c="dimmed">
                {t('limitsLine', {
                  maxFileSize: limits.max_file_size_mib,
                  maxTaskSize: formatLimitGiB(limits.max_task_size_gib, i18n.language),
                  maxFiles: limits.max_files_per_task,
                  maxPdfPages: limits.max_pdf_pages,
                })}
              </Text>
            </Stack>

            {rejectedFiles.length > 0 ? (
              <StatusBanner
                tone="error"
                title={t('uploadUnsupportedTitle')}
                onDismiss={() => setRejectedFiles([])}
              >
                <Stack gap={2} mah={140} style={{ overflowY: 'auto' }}>
                  {rejectedFiles.map((name, index) => (
                    <Text key={`${name}-${index}`} size="sm" style={{ overflowWrap: 'anywhere' }}>
                      {name}
                    </Text>
                  ))}
                </Stack>
                <Text size="sm" mt="xs">
                  {t('uploadUnsupportedHint')}
                </Text>
              </StatusBanner>
            ) : null}

            {duplicateFiles.length > 0 ? (
              <StatusBanner
                tone="warning"
                title={t('uploadDuplicateTitle')}
                durationMs={STATUS_BANNER_EXTENDED_MS}
                onDismiss={() => setDuplicateFiles([])}
              >
                <Stack gap={2} mah={140} style={{ overflowY: 'auto' }}>
                  {duplicateFiles.map((name, index) => (
                    <Text key={`${name}-${index}`} size="sm" style={{ overflowWrap: 'anywhere' }}>
                      {name}
                    </Text>
                  ))}
                </Stack>
              </StatusBanner>
            ) : null}

            {oversizeFiles.length > 0 || fileNotice ? (
              <StatusBanner
                tone="error"
                title={
                  oversizeFileIsOverLimit
                    ? t(inTelegram ? 'uploadTooLargeTitleBot' : 'uploadTooLargeTitle', {
                        maxFileSize: limits.max_file_size_mib,
                      })
                    : t(inTelegram ? 'uploadTotalTooLargeTitleBot' : 'uploadTotalTooLargeTitle', {
                        maxTaskSize: formatLimitGiB(limits.max_task_size_gib, i18n.language),
                      })
                }
                durationMs={STATUS_BANNER_EXTENDED_MS}
                onDismiss={() => {
                  setOversizeFiles([]);
                  setSelectedOversizeFile(null);
                  setOversizeIsTotal(false);
                }}
              >
                <Stack gap={2} mah={140} style={{ overflowY: 'auto' }}>
                  {oversizeFiles.map((file, index) => (
                    <button
                      key={`${file.name}-${file.size}-${index}`}
                      type="button"
                      className="mp-upload-oversize-file"
                      onClick={() => setSelectedOversizeFile(file)}
                    >
                      <Text size="sm" style={{ overflowWrap: 'anywhere' }}>
                        {file.name}
                      </Text>
                    </button>
                  ))}
                </Stack>
                {fileNotice ? (
                  <Text size="sm" mt="xs" style={{ overflowWrap: 'anywhere' }}>
                    {fileNotice}
                  </Text>
                ) : null}
                <Text size="sm" mt="xs">
                  {oversizeFileIsOverLimit
                    ? t(inTelegram ? 'uploadTooLargeHintBot' : 'uploadTooLargeHint')
                    : t(inTelegram ? 'uploadTotalTooLargeHintBot' : 'uploadTotalTooLargeHint')}
                </Text>
              </StatusBanner>
            ) : null}

            {files.length > 0 ? (
              <Stack gap="xs">
                <Group justify="space-between" align="center">
                  <Text size="xs" fw={600} c="dimmed">
                    {t('uploadFilesLabel')} ({files.length})
                  </Text>
                  <Button
                    variant="subtle"
                    color="gray"
                    size="compact-xs"
                    onClick={clearFiles}
                    disabled={busy}
                  >
                    {t('uploadFilesClear')}
                  </Button>
                </Group>

                {filesPagination.pageItems.map((file, index) => {
                  const absoluteIndex = filesPagination.startIndex + index;
                  return (
                    <Group
                      key={fileKey(file, absoluteIndex)}
                      justify="space-between"
                      align="center"
                      wrap="nowrap"
                      gap="sm"
                      p="sm"
                      className="mp-surface-subtle mp-upload-file-row"
                      data-over-limit={
                        file.size > maxFileBytes || totalOverLimit ? 'true' : undefined
                      }
                      role={file.size > maxFileBytes || totalOverLimit ? 'button' : undefined}
                      tabIndex={file.size > maxFileBytes || totalOverLimit ? 0 : undefined}
                      aria-label={
                        file.size > maxFileBytes || totalOverLimit
                          ? t('uploadFileDetailsAria', { name: file.name })
                          : undefined
                      }
                      onClick={() => {
                        if (file.size > maxFileBytes || totalOverLimit) {
                          setSelectedOversizeFile(file);
                        }
                      }}
                      onKeyDown={(event) => {
                        if (
                          event.target === event.currentTarget &&
                          (event.key === 'Enter' || event.key === ' ') &&
                          (file.size > maxFileBytes || totalOverLimit)
                        ) {
                          event.preventDefault();
                          setSelectedOversizeFile(file);
                        }
                      }}
                    >
                      <Group gap="sm" wrap="nowrap" style={{ minWidth: 0, flex: 1 }}>
                        <Badge variant="light" color="gray" size="sm" style={{ flexShrink: 0 }}>
                          {fileExtension(file.name)}
                        </Badge>
                        <Stack gap={1} style={{ minWidth: 0, flex: 1 }}>
                          <Text size="sm" fw={500} style={{ wordBreak: 'break-word' }}>
                            {file.name}
                          </Text>
                          <Text size="xs" c="dimmed">
                            {formatFileSize(file.size)}
                          </Text>
                        </Stack>
                      </Group>
                      <div onClick={(event) => event.stopPropagation()}>
                        <CloseButton
                          aria-label={t('uploadFileRemoveAria', { name: file.name })}
                          onClick={() => removeFile(absoluteIndex)}
                          disabled={busy}
                        />
                      </div>
                    </Group>
                  );
                })}
                <ListPagination
                  page={filesPagination.page}
                  totalPages={filesPagination.totalPages}
                  pageSize={filesPagination.pageSize}
                  totalItems={filesPagination.totalItems}
                  onChange={filesPagination.setPage}
                  onPageSizeChange={filesPagination.setPageSize}
                  ariaLabel={t('uploadFilesLabel')}
                />
              </Stack>
            ) : null}

            <div>
              <Anchor
                component="button"
                type="button"
                size="xs"
                onClick={(event) => {
                  if (showInstructions) {
                    event.currentTarget.blur();
                  }
                  setShowInstructions((open) => !open);
                }}
              >
                {t('instructionsToggle')}
              </Anchor>
              <Collapse in={showInstructions}>
                <Textarea
                  mt="xs"
                  label={t('taskInstructionsLabel')}
                  placeholder={t('taskInstructionsPlaceholder')}
                  minRows={2}
                  value={instructions}
                  onChange={(event) => onInstructionsChange(event.currentTarget.value)}
                />
              </Collapse>
            </div>

            <Group>
              <Button onClick={onSubmit} loading={uploading} disabled={files.length === 0 || busy}>
                {t('uploadSubmit')}
              </Button>
              {uploading && onCancelUpload ? (
                <Button variant="light" color="red" onClick={onCancelUpload}>
                  {t('uploadCancel')}
                </Button>
              ) : null}
            </Group>
          </Stack>
        </div>

        <div
          className="mp-surface mp-recent-panel"
          data-empty={recentUploads.length === 0 ? 'true' : 'false'}
          style={{ padding: '18px 20px' }}
        >
          <Stack gap="xs">
            <Text size="sm" fw={600}>
              {t('recentUploadsTitle')}
            </Text>
            {recentUploads.length === 0 ? (
              <Text size="xs" c="dimmed">
                {t('adminJobsEmpty')}
              </Text>
            ) : (
              <>
                {recentPagination.pageItems.map((item) => (
                  <button
                    key={item.jobId}
                    type="button"
                    className="mp-recent-row"
                    onClick={() => onOpenRecent(item.jobId)}
                    disabled={busy}
                  >
                    <Stack gap={2} style={{ minWidth: 0, flex: 1 }}>
                      <TruncatedText size="sm" fw={500}>
                        {item.label === RECENT_FROM_CHAT_LABEL ? t('recentFromChat') : item.label}
                      </TruncatedText>
                      <Text size="xs" c="dimmed">
                        {t('recentFilesCount', { count: item.fileCount })}
                      </Text>
                    </Stack>
                    <Text size="xs" fw={600}>
                      {t('loadJob')}
                    </Text>
                  </button>
                ))}
                <ListPagination
                  page={recentPagination.page}
                  totalPages={recentPagination.totalPages}
                  pageSize={recentPagination.pageSize}
                  totalItems={recentPagination.totalItems}
                  onChange={recentPagination.setPage}
                  onPageSizeChange={recentPagination.setPageSize}
                  ariaLabel={t('recentUploadsTitle')}
                />
              </>
            )}
          </Stack>
        </div>
      </div>

      <Group justify="center">
        <Anchor
          component="button"
          type="button"
          size="xs"
          c="dimmed"
          onClick={(event) => {
            if (showOpenByCode) {
              event.currentTarget.blur();
            }
            setShowOpenByCode((open) => !open);
          }}
        >
          {showOpenByCode ? t('hideOpenOther') : t('openOtherUpload')}
        </Anchor>
      </Group>

      <Collapse in={showOpenByCode}>
        <div className="mp-surface" style={{ padding: '16px 24px' }}>
          <form
            onSubmit={(event) => {
              event.preventDefault();
              if (!busy && jobInput.trim()) {
                onLoadJob();
              }
            }}
          >
            <Group align="flex-end" grow>
              <TextInput
                label={t('jobIdLabel')}
                placeholder={t('jobIdPlaceholder')}
                value={jobInput}
                onChange={(event) => onJobInputChange(event.currentTarget.value)}
                onClick={(event) => {
                  if (event.detail >= 3) {
                    event.currentTarget.select();
                  }
                }}
              />
              <Button type="submit" loading={loadingJob} disabled={busy || !jobInput.trim()}>
                {t('loadJob')}
              </Button>
            </Group>
          </form>
        </div>
      </Collapse>
    </Stack>
  );
}
