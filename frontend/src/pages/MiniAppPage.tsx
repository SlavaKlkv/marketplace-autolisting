import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Badge,
  Button,
  Card,
  Checkbox,
  FileInput,
  Group,
  Progress,
  SegmentedControl,
  Stack,
  Text,
  Textarea,
  TextInput,
  Title,
} from '@mantine/core';
import { useTranslation } from 'react-i18next';

import {
  ApiError,
  acceptSuitableCandidates,
  answerClarification,
  bulkReviewCards,
  completeUpload,
  createJob,
  createUploadSession,
  fetchCard,
  fetchCards,
  fetchJobProgress,
  reviewCard,
  sendUserRequest,
  type CardDetail,
  type CardLocaleCode,
  type CardSummary,
  type JobProgress,
  type MetaPayload,
} from '../api/client';

interface MiniAppPageProps {
  meta?: MetaPayload;
}

const DEFAULT_FORMATS = [
  'PDF',
  'DOCX',
  'PPTX',
  'JPEG',
  'PNG',
  'TIFF',
  'WEBP',
  'TXT',
  'CSV',
  'XLSX',
];

export function MiniAppPage({ meta }: MiniAppPageProps) {
  const { t } = useTranslation();
  const formats = meta?.supported_formats ?? DEFAULT_FORMATS;
  const limits = meta?.limits ?? {
    max_file_size_mib: 256,
    max_task_size_gib: 1,
    max_files_per_task: 20,
    max_pdf_pages: 500,
    multipart_threshold_mib: 100,
  };

  const [files, setFiles] = useState<File[]>([]);
  const [instructions, setInstructions] = useState('');
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [jobId, setJobId] = useState('');
  const [jobInput, setJobInput] = useState('');
  const [progress, setProgress] = useState<JobProgress | null>(null);
  const [cards, setCards] = useState<CardSummary[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [activeCardId, setActiveCardId] = useState<string | null>(null);
  const [cardDetail, setCardDetail] = useState<CardDetail | null>(null);
  const [locale, setLocale] = useState<CardLocaleCode>('ru');
  const [requestText, setRequestText] = useState('');
  const [clarificationAnswer, setClarificationAnswer] = useState('');

  const activeLocale = useMemo(
    () => cardDetail?.locales.find((item) => item.locale === locale) ?? cardDetail?.locales[0],
    [cardDetail, locale],
  );

  const loadJob = useCallback(async (id: string) => {
    const normalized = id.trim();
    if (!normalized) {
      return;
    }
    setJobId(normalized);
    const [nextProgress, nextCards] = await Promise.all([
      fetchJobProgress(normalized),
      fetchCards(normalized),
    ]);
    setProgress(nextProgress);
    setCards(nextCards);
    if (nextCards.length > 0) {
      setActiveCardId((current) => current ?? nextCards[0].card_id);
    }
  }, []);

  useEffect(() => {
    if (!jobId) {
      return;
    }
    const timer = window.setInterval(() => {
      void fetchJobProgress(jobId)
        .then(setProgress)
        .catch(() => undefined);
    }, 2500);
    return () => window.clearInterval(timer);
  }, [jobId]);

  useEffect(() => {
    if (!activeCardId) {
      setCardDetail(null);
      return;
    }
    void fetchCard(activeCardId)
      .then(setCardDetail)
      .catch((error: unknown) => {
        setStatus(error instanceof Error ? error.message : t('uploadFailed'));
      });
  }, [activeCardId, t]);

  const onSubmit = async () => {
    if (files.length === 0) {
      setStatus(t('uploadSelectFiles'));
      return;
    }
    setBusy(true);
    setStatus(null);
    try {
      const job = await createJob({ task_instructions: instructions || undefined });
      for (const file of files) {
        const session = await createUploadSession({
          job_id: job.id,
          filename: file.name,
          content_type: file.type || 'application/octet-stream',
          size_bytes: file.size,
        });
        if (!session.multipart && session.upload_url) {
          const put = await fetch(session.upload_url, {
            method: 'PUT',
            headers: session.headers,
            body: file,
          });
          if (!put.ok) {
            throw new Error(`S3 PUT failed: ${put.status}`);
          }
        }
        await completeUpload({
          job_id: job.id,
          object_key: session.object_key,
          filename: file.name,
          declared_mime_type: file.type || undefined,
          expected_size_bytes: file.size,
        });
      }
      setJobInput(job.id);
      await loadJob(job.id);
      setStatus(t('uploadSuccess', { jobId: job.id, count: files.length }));
    } catch (error) {
      setStatus(error instanceof Error ? error.message : t('uploadFailed'));
    } finally {
      setBusy(false);
    }
  };

  const guard = cardDetail
    ? { version: cardDetail.version, fingerprint: cardDetail.fingerprint }
    : null;

  const runCardAction = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setStatus(null);
    try {
      await action();
      if (jobId) {
        await loadJob(jobId);
      }
      if (activeCardId) {
        setCardDetail(await fetchCard(activeCardId));
      }
    } catch (error) {
      if (error instanceof ApiError && error.code === 'STALE_APPROVAL') {
        setStatus(t('staleApproval'));
      } else {
        setStatus(error instanceof Error ? error.message : t('uploadFailed'));
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <Stack gap="md">
      <Card withBorder radius="md" padding="lg">
        <Stack gap="md">
          <Title order={2}>{t('miniAppHeading')}</Title>
          <Text size="sm" c="dimmed">
            {t('miniAppDescription')}
          </Text>

          <div>
            <Text size="xs" fw={600} mb="xs">
              {t('supportedFormatsLabel')}
            </Text>
            <Group gap="xs">
              {formats.map((format) => (
                <Badge key={format} variant="light" color="gray">
                  {format}
                </Badge>
              ))}
            </Group>
          </div>

          <div>
            <Text size="xs" fw={600} mb="xs">
              {t('limitsLabel')}
            </Text>
            <Text size="sm" c="dimmed">
              {`≤ ${limits.max_file_size_mib} MiB / файл · ≤ ${limits.max_task_size_gib} GiB / задача · ≤ ${limits.max_files_per_task} файлов · ≤ ${limits.max_pdf_pages} стр. PDF`}
            </Text>
          </div>

          <FileInput
            label={t('uploadFilesLabel')}
            placeholder={t('uploadFilesPlaceholder')}
            multiple
            value={files}
            onChange={(value) => setFiles(Array.isArray(value) ? value : value ? [value] : [])}
          />
          <Textarea
            label={t('taskInstructionsLabel')}
            placeholder={t('taskInstructionsPlaceholder')}
            minRows={3}
            value={instructions}
            onChange={(event) => setInstructions(event.currentTarget.value)}
          />
          <Button onClick={() => void onSubmit()} loading={busy}>
            {t('uploadSubmit')}
          </Button>
        </Stack>
      </Card>

      <Card withBorder radius="md" padding="lg">
        <Stack gap="sm">
          <Title order={3}>{t('reviewHeading')}</Title>
          <Group align="flex-end" grow>
            <TextInput
              label={t('jobIdLabel')}
              placeholder={t('jobIdPlaceholder')}
              value={jobInput}
              onChange={(event) => setJobInput(event.currentTarget.value)}
            />
            <Button
              onClick={() =>
                void loadJob(jobInput).catch((error: unknown) => {
                  setStatus(error instanceof Error ? error.message : t('uploadFailed'));
                })
              }
            >
              {t('loadJob')}
            </Button>
          </Group>

          {progress ? (
            <Stack gap="xs">
              <Group justify="space-between">
                <Text size="sm">
                  {t('progressLabel')}: {progress.workflow_status}
                </Text>
                <Text size="sm" c="dimmed">
                  {progress.percent}%
                </Text>
              </Group>
              <Progress value={progress.percent} />
              <Text size="xs" c="dimmed">
                {t('progressDetails', {
                  succeeded: progress.stages_succeeded,
                  failed: progress.stages_failed,
                  cards: progress.cards_total,
                  approved: progress.cards_approved,
                })}
              </Text>
            </Stack>
          ) : null}

          {cards.length > 0 ? (
            <Stack gap="xs">
              <Group justify="space-between">
                <Text fw={600}>{t('cardsListLabel')}</Text>
                <Group gap="xs">
                  <Button
                    size="xs"
                    variant="light"
                    disabled={selectedIds.length === 0 || busy}
                    onClick={() =>
                      void runCardAction(async () => {
                        await bulkReviewCards({
                          decision: 'APPROVED',
                          items: cards
                            .filter((card) => selectedIds.includes(card.card_id))
                            .map((card) => ({
                              card_id: card.card_id,
                              version: card.version,
                              fingerprint: card.fingerprint,
                            })),
                        });
                      })
                    }
                  >
                    {t('bulkApprove')}
                  </Button>
                  <Button
                    size="xs"
                    variant="light"
                    color="red"
                    disabled={selectedIds.length === 0 || busy}
                    onClick={() =>
                      void runCardAction(async () => {
                        await bulkReviewCards({
                          decision: 'REJECTED',
                          items: cards
                            .filter((card) => selectedIds.includes(card.card_id))
                            .map((card) => ({
                              card_id: card.card_id,
                              version: card.version,
                              fingerprint: card.fingerprint,
                            })),
                        });
                      })
                    }
                  >
                    {t('bulkReject')}
                  </Button>
                </Group>
              </Group>
              {cards.map((card) => (
                <Group key={card.card_id} justify="space-between" wrap="nowrap">
                  <Checkbox
                    checked={selectedIds.includes(card.card_id)}
                    onChange={(event) => {
                      const checked = event.currentTarget.checked;
                      setSelectedIds((current) =>
                        checked
                          ? [...current, card.card_id]
                          : current.filter((id) => id !== card.card_id),
                      );
                    }}
                    label={`${card.title ?? card.card_id} · v${card.version}`}
                  />
                  <Button
                    size="compact-xs"
                    variant={activeCardId === card.card_id ? 'filled' : 'subtle'}
                    onClick={() => setActiveCardId(card.card_id)}
                  >
                    {t('openCard')}
                  </Button>
                </Group>
              ))}
            </Stack>
          ) : null}
        </Stack>
      </Card>

      {cardDetail && guard ? (
        <Card withBorder radius="md" padding="lg">
          <Stack gap="md">
            <Group justify="space-between" align="flex-start">
              <div>
                <Title order={3}>{t('sideBySideHeading')}</Title>
                <Text size="sm" c="dimmed">
                  {cardDetail.card_id} · v{cardDetail.version} · {cardDetail.approval_status}
                </Text>
              </div>
              <SegmentedControl
                size="xs"
                value={locale}
                onChange={(value) => setLocale(value as CardLocaleCode)}
                data={[
                  { label: 'RU', value: 'ru' },
                  { label: 'EN', value: 'en' },
                  { label: '中文', value: 'zh-CN' },
                ]}
              />
            </Group>

            <Group align="flex-start" grow preventGrowOverflow={false}>
              <Stack gap="xs" style={{ flex: 1, minWidth: 220 }}>
                <Text fw={600}>{t('originalColumn')}</Text>
                <Text size="sm">{activeLocale?.original_title ?? '—'}</Text>
                <Text size="sm" c="dimmed">
                  {activeLocale?.original_description ?? '—'}
                </Text>
                {activeLocale?.is_original ? (
                  <Badge color="grape" variant="light">
                    {activeLocale.origin_label || t('originalMarker')}
                  </Badge>
                ) : null}
              </Stack>
              <Stack gap="xs" style={{ flex: 1, minWidth: 220 }}>
                <Text fw={600}>{t('localizedColumn')}</Text>
                <Text size="sm">{activeLocale?.title ?? cardDetail.title ?? '—'}</Text>
                <Text size="sm" c="dimmed">
                  {activeLocale?.description ?? '—'}
                </Text>
                <Group gap="xs">
                  {Object.entries(cardDetail.field_origins).map(([field, origin]) => (
                    <Badge key={field} variant="outline" color="gray">
                      {field}: {origin}
                    </Badge>
                  ))}
                </Group>
              </Stack>
            </Group>

            <Group>
              <Button
                loading={busy}
                onClick={() =>
                  void runCardAction(async () => {
                    await reviewCard(cardDetail.card_id, {
                      ...guard,
                      decision: 'APPROVED',
                    });
                  })
                }
              >
                {t('approveCard')}
              </Button>
              <Button
                color="red"
                variant="light"
                loading={busy}
                onClick={() =>
                  void runCardAction(async () => {
                    await reviewCard(cardDetail.card_id, {
                      ...guard,
                      decision: 'REJECTED',
                    });
                  })
                }
              >
                {t('rejectCard')}
              </Button>
            </Group>

            <Stack gap="xs">
              <Text fw={600}>{t('enrichmentHeading')}</Text>
              {cardDetail.review_items.length === 0 ? (
                <Text size="sm" c="dimmed">
                  {t('enrichmentEmpty')}
                </Text>
              ) : (
                cardDetail.review_items.map((item) => (
                  <Group key={item.id} justify="space-between">
                    <Text size="sm">
                      {item.target_field}: {item.candidate_value ?? '—'}
                    </Text>
                    <Badge variant="light">{item.source_type ?? item.status}</Badge>
                  </Group>
                ))
              )}
              <Button
                variant="light"
                disabled={cardDetail.review_items.length === 0 || busy}
                onClick={() =>
                  void runCardAction(async () => {
                    await acceptSuitableCandidates(cardDetail.card_id, guard);
                  })
                }
              >
                {t('acceptSuitable')}
              </Button>
            </Stack>

            <Stack gap="xs">
              <Text fw={600}>{t('mediaHeading')}</Text>
              {cardDetail.media.length === 0 ? (
                <Text size="sm" c="dimmed">
                  {t('mediaEmpty')}
                </Text>
              ) : (
                cardDetail.media.map((item) => (
                  <Text key={item.id} size="sm">
                    {item.storage_key}
                    {item.is_primary ? ` · ${t('mediaPrimary')}` : ''}
                    {item.is_excluded ? ` · ${t('mediaExcluded')}` : ''}
                  </Text>
                ))
              )}
            </Stack>

            <Stack gap="xs">
              <Text fw={600}>{t('readinessHeading')}</Text>
              <Badge color={cardDetail.readiness.ready ? 'teal' : 'yellow'}>
                {cardDetail.readiness.ready ? t('readinessReady') : t('readinessBlocked')}
              </Badge>
              {cardDetail.readiness.checks.map((check) => (
                <Text key={check.code} size="sm" c={check.ok ? 'dimmed' : 'red'}>
                  {check.code}: {check.message}
                </Text>
              ))}
            </Stack>

            <Stack gap="xs">
              <Text fw={600}>{t('clarificationHeading')}</Text>
              {cardDetail.clarifications.map((item) => (
                <Stack key={item.id} gap={4}>
                  <Text size="sm">{item.question_text}</Text>
                  <Group align="flex-end">
                    <TextInput
                      style={{ flex: 1 }}
                      value={clarificationAnswer}
                      onChange={(event) => setClarificationAnswer(event.currentTarget.value)}
                      placeholder={t('clarificationAnswerPlaceholder')}
                    />
                    <Button
                      size="xs"
                      disabled={!clarificationAnswer.trim() || busy}
                      onClick={() =>
                        void runCardAction(async () => {
                          await answerClarification(item.question_id, {
                            answer_text: clarificationAnswer,
                            question_version: item.question_version,
                          });
                          setClarificationAnswer('');
                        })
                      }
                    >
                      {t('sendAnswer')}
                    </Button>
                  </Group>
                </Stack>
              ))}
              <Textarea
                label={t('freeRequestLabel')}
                minRows={2}
                value={requestText}
                onChange={(event) => setRequestText(event.currentTarget.value)}
              />
              <Button
                variant="light"
                disabled={!requestText.trim() || busy}
                onClick={() =>
                  void runCardAction(async () => {
                    await sendUserRequest(cardDetail.card_id, { text: requestText });
                    setRequestText('');
                  })
                }
              >
                {t('sendRequest')}
              </Button>
            </Stack>
          </Stack>
        </Card>
      ) : null}

      {status ? (
        <Text size="sm" c="dimmed">
          {status}
        </Text>
      ) : null}
    </Stack>
  );
}
