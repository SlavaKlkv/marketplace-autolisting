import { useEffect, useRef, useState } from 'react';
import {
  Badge,
  Box,
  Button,
  Group,
  Loader,
  Progress,
  Stack,
  Text,
  Title,
  Tooltip,
} from '@mantine/core';
import { useTranslation } from 'react-i18next';

import { type JobProgress } from '../../api/client';
import { getWorkflowStatusMeta } from '../../utils/statusLabels';
import { StatusBanner } from '../StatusBanner';

export type JobProgressPendingAction = 'pause' | 'resume' | 'stop' | 'cancel' | 'skip' | 'ai';

export interface JobProgressHeaderProps {
  progress: JobProgress | null;
  cardsCount: number;
  isCancelled: boolean;
  isWaitingCards: boolean;
  busy: boolean;
  /** Действие, которое выполняется прямо сейчас — спиннер только на его кнопке. */
  pendingAction?: JobProgressPendingAction | null;
  onPauseProcessing?: () => void;
  onResumeProcessing?: () => void;
  onStopProcessing?: () => void;
  onCancelProcessing?: () => void;
  onSkipFileRetries?: () => void;
  onAIDecision?: (decision: 'retry_ai' | 'deterministic') => void;
}

/**
 * Обработка завершена: бэкенд не помечает APPROVED/PARTIALLY_APPROVED терминальными,
 * но решение по карточкам уже принято — управлять обработкой нельзя.
 */
function isFinishedWorkflowStatus(progress: JobProgress): boolean {
  return (
    progress.is_terminal || ['APPROVED', 'PARTIALLY_APPROVED'].includes(progress.workflow_status)
  );
}

/** Определяет активный номер этапа пайплайна (1..3) для компактного индикатора. */
function getActivePipelineStage(progress: JobProgress | null): 1 | 2 | 3 | null {
  if (!progress || isFinishedWorkflowStatus(progress)) {
    return null;
  }
  // current_stage надёжнее workflow_status: AI-resume мог оставить PROCESSING.
  if (progress.current_stage === 'card_content') {
    return 3;
  }
  const status = progress.workflow_status;
  if (
    [
      'AWAITING_UPLOAD',
      'SCANNING',
      'PENDING',
      'RUNNING',
      'PROCESSING',
      'AWAITING_CLARIFICATION',
      'RETRYING_FILES',
    ].includes(status)
  ) {
    return 1;
  }
  if (status === 'MATCHING' || status === 'WEB_ENRICHMENT') {
    return 2;
  }
  if (['GENERATING_CARDS', 'AWAITING_AI_DECISION', 'PAUSED'].includes(status)) {
    return 3;
  }
  return null;
}

/** Шапка секции проверки: индикатор этапов, статус задачи, плавный прогресс-бар и блок AI-решения. */
export function JobProgressHeader({
  progress,
  cardsCount,
  isCancelled,
  isWaitingCards,
  busy,
  pendingAction = null,
  onPauseProcessing,
  onResumeProcessing,
  onStopProcessing,
  onCancelProcessing,
  onSkipFileRetries,
  onAIDecision,
}: JobProgressHeaderProps) {
  const { t } = useTranslation();
  const cardsExpected = progress?.cards_expected ?? 0;
  const creatingCards =
    ['GENERATING_CARDS', 'AWAITING_AI_DECISION'].includes(progress?.workflow_status ?? '') ||
    progress?.current_stage === 'card_content';
  const isMatching = progress?.workflow_status === 'MATCHING';
  const targetPercent =
    creatingCards && cardsExpected > 0
      ? Math.min(100, Math.round((100 * (progress?.cards_total ?? 0)) / cardsExpected))
      : Math.max(0, Math.min(100, progress?.percent ?? 0));
  const hasProgress = progress !== null;
  const isTerminal = progress ? isFinishedWorkflowStatus(progress) : false;
  const displayWorkflowStatus =
    creatingCards &&
    progress &&
    !['GENERATING_CARDS', 'AWAITING_AI_DECISION', 'PAUSED'].includes(progress.workflow_status)
      ? 'GENERATING_CARDS'
      : (progress?.workflow_status ?? '');

  const [displayedPercent, setDisplayedPercent] = useState(targetPercent);
  const displayedPercentRef = useRef(displayedPercent);
  displayedPercentRef.current = displayedPercent;
  const previousJobIdRef = useRef(progress?.job_id ?? null);

  useEffect(() => {
    const jobId = progress?.job_id ?? null;
    if (previousJobIdRef.current !== jobId) {
      previousJobIdRef.current = jobId;
      setDisplayedPercent(targetPercent);
      return;
    }
    const currentPercent = displayedPercentRef.current;
    if (currentPercent >= targetPercent || !hasProgress || isTerminal) {
      setDisplayedPercent(targetPercent);
      return;
    }
    const delay = Math.max(25, Math.min(80, Math.floor(600 / (targetPercent - currentPercent))));
    const timer = window.setInterval(() => {
      setDisplayedPercent((current) => {
        if (current >= targetPercent) {
          window.clearInterval(timer);
          return targetPercent;
        }
        return current + 1;
      });
    }, delay);
    return () => window.clearInterval(timer);
  }, [progress?.job_id, isTerminal, hasProgress, targetPercent]);

  const statusMeta = progress ? getWorkflowStatusMeta(displayWorkflowStatus, t) : null;
  const activeStage = getActivePipelineStage(progress);
  const headingText =
    progress?.workflow_status === 'RETRYING_FILES'
      ? t('retryFilesHeading')
      : creatingCards
        ? t('cardProgress')
        : progress?.workflow_status === 'MATCHING'
          ? t('matchingProducts')
          : isCancelled || isWaitingCards
            ? t('processingHeading')
            : t('reviewHeading');
  const normalizedHeading = headingText.trim().toLowerCase();
  const showStatusBadge = Boolean(
    statusMeta && statusMeta.label.trim().toLowerCase() !== normalizedHeading,
  );
  const showStatusDescription = Boolean(
    statusMeta?.description && statusMeta.description.trim().toLowerCase() !== normalizedHeading,
  );
  const showProgressBar = !isMatching && displayedPercent < 100;
  const pipelineStages: Array<{ step: 1 | 2 | 3; label: string }> = [
    { step: 1, label: t('fileProgress') },
    { step: 2, label: t('matchingProducts') },
    { step: 3, label: t('cardProgress') },
  ];

  return (
    <>
      {activeStage ? (
        <Group
          gap={0}
          align="center"
          wrap="nowrap"
          role="list"
          aria-label={t('overallProgress')}
          style={{ width: '100%', maxWidth: 200 }}
        >
          {pipelineStages.map(({ step, label }, index) => {
            const isCompleted = step < activeStage;
            const isActive = step === activeStage;
            const state = isActive ? 'active' : isCompleted ? 'completed' : 'pending';
            return (
              <Group
                key={step}
                gap={0}
                align="center"
                wrap="nowrap"
                style={{ flex: index < pipelineStages.length - 1 ? 1 : '0 0 auto' }}
              >
                <Box
                  role="listitem"
                  aria-current={isActive ? 'step' : undefined}
                  aria-label={`${step}. ${label}`}
                  title={label}
                  data-stage-step={step}
                  data-stage-state={state}
                  style={{
                    width: 24,
                    height: 24,
                    borderRadius: '999px',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    fontSize: 12,
                    fontWeight: 600,
                    flexShrink: 0,
                    backgroundColor: isActive
                      ? 'var(--mantine-primary-color-filled)'
                      : isCompleted
                        ? 'var(--mantine-primary-color-light)'
                        : 'transparent',
                    color: isActive
                      ? 'var(--mantine-color-body)'
                      : isCompleted
                        ? 'var(--mantine-primary-color-light-color)'
                        : 'var(--mantine-color-dimmed)',
                    border: isActive
                      ? '1px solid var(--mantine-primary-color-filled)'
                      : isCompleted
                        ? '1px solid var(--mantine-primary-color-light-color)'
                        : '1px solid var(--mantine-color-default-border)',
                  }}
                >
                  {step}
                </Box>
                {index < pipelineStages.length - 1 ? (
                  <Box
                    aria-hidden="true"
                    style={{
                      flex: 1,
                      height: 2,
                      marginInline: 6,
                      borderRadius: 1,
                      backgroundColor: isCompleted
                        ? 'var(--mantine-primary-color-filled)'
                        : 'var(--mantine-color-default-border)',
                    }}
                  />
                ) : null}
              </Group>
            );
          })}
        </Group>
      ) : null}

      <Group justify="space-between" align="center" wrap="wrap" gap="sm" style={{ minHeight: 32 }}>
        <Group gap="sm" align="center" wrap="wrap">
          <Title order={2} size="h3">
            {headingText}
          </Title>
          {isMatching ? <Loader size="xs" aria-label={t('matchingInProgress')} /> : null}
          {showStatusBadge && statusMeta ? (
            <Badge color={statusMeta.color} variant="light" size="md">
              {statusMeta.label}
            </Badge>
          ) : null}
        </Group>

        <Group gap="xs" wrap="wrap">
          {progress?.workflow_status === 'RETRYING_FILES' && onSkipFileRetries ? (
            <Button
              variant="default"
              size="xs"
              loading={pendingAction === 'skip'}
              disabled={busy}
              onClick={onSkipFileRetries}
            >
              {t('skipFileRetries')}
            </Button>
          ) : null}
          {onPauseProcessing &&
          progress &&
          !isTerminal &&
          [
            'SCANNING',
            'PROCESSING',
            'RETRYING_FILES',
            'MATCHING',
            'WEB_ENRICHMENT',
            'GENERATING_CARDS',
          ].includes(progress.workflow_status) ? (
            <Tooltip label={t('pauseProcessingHint')} withArrow multiline maw={280} openDelay={200}>
              <span>
                <Button
                  variant="default"
                  size="xs"
                  onClick={onPauseProcessing}
                  loading={pendingAction === 'pause'}
                  disabled={busy}
                  title={t('pauseProcessingHint')}
                >
                  {t('pauseProcessing')}
                </Button>
              </span>
            </Tooltip>
          ) : null}
          {onResumeProcessing && progress?.workflow_status === 'PAUSED' ? (
            <Button
              variant="light"
              color="teal"
              size="xs"
              onClick={onResumeProcessing}
              loading={pendingAction === 'resume'}
              disabled={busy}
            >
              {t('resumeProcessing')}
            </Button>
          ) : null}
          {onStopProcessing &&
          progress &&
          !isTerminal &&
          [
            'SCANNING',
            'PROCESSING',
            'RETRYING_FILES',
            'MATCHING',
            'WEB_ENRICHMENT',
            'GENERATING_CARDS',
            'PAUSED',
          ].includes(progress.workflow_status) ? (
            <Tooltip label={t('stopProcessingHint')} withArrow multiline maw={280} openDelay={200}>
              <span>
                <Button
                  variant="light"
                  color="orange"
                  size="xs"
                  onClick={onStopProcessing}
                  loading={pendingAction === 'stop'}
                  disabled={busy}
                  title={t('stopProcessingHint')}
                >
                  {t('stopProcessing')}
                </Button>
              </span>
            </Tooltip>
          ) : null}
          {onCancelProcessing && progress && !isTerminal ? (
            <Tooltip
              label={t('cancelProcessingHint')}
              withArrow
              multiline
              maw={280}
              openDelay={200}
            >
              <span>
                <Button
                  variant="light"
                  color="red"
                  size="xs"
                  onClick={onCancelProcessing}
                  loading={pendingAction === 'cancel'}
                  disabled={busy}
                  title={t('cancelProcessingHint')}
                >
                  {t('cancelProcessing')}
                </Button>
              </span>
            </Tooltip>
          ) : null}
        </Group>
      </Group>

      {progress?.processing_outcome === 'COMPLETED_WITH_ERRORS' && cardsCount > 0 ? (
        <Text size="xs" c="dimmed">
          {t('cardCreationProgress', {
            done: progress.cards_total || cardsCount,
            total:
              (progress.cards_expected ?? 0) > 0
                ? (progress.cards_expected ?? 0)
                : Math.max(progress.cards_total, cardsCount),
          })}
        </Text>
      ) : null}

      {progress && !isTerminal ? (
        <Stack gap="xs">
          {showStatusDescription || showProgressBar ? (
            <Group
              justify="space-between"
              align="center"
              wrap="wrap"
              gap="xs"
              style={{ minHeight: 22 }}
            >
              {showStatusDescription ? (
                <Text size="sm" c="dimmed">
                  {statusMeta?.description}
                </Text>
              ) : null}
              {showProgressBar ? (
                <Text size="sm" fw={600} ml="auto">
                  {`${
                    creatingCards
                      ? t('cardProgress')
                      : progress.workflow_status === 'RETRYING_FILES'
                        ? t('retryFilesProgress')
                        : t('fileProgress')
                  }: ${displayedPercent}%`}
                </Text>
              ) : null}
            </Group>
          ) : null}
          {showProgressBar ? (
            <Progress
              value={displayedPercent}
              animated={
                !isTerminal &&
                !['AWAITING_AI_DECISION', 'PAUSED'].includes(progress.workflow_status)
              }
              size="md"
            />
          ) : null}
          {creatingCards && (progress.cards_expected ?? 0) > 0 ? (
            <Text size="xs" c="dimmed">
              {t('cardCreationProgress', {
                done: progress.cards_total,
                total: progress.cards_expected ?? 0,
              })}
            </Text>
          ) : null}
          {activeStage && progress.current_stage ? (
            <Text size="xs" c="dimmed">
              {t('currentProcessingStage', {
                stage: t(
                  (
                    {
                      source_parse: 'stageSourceParse',
                      catalog_extract: 'stageCatalogExtract',
                      product_structuring: 'stageProductStructuring',
                      card_content: 'stageCardContent',
                    } as Record<string, string>
                  )[progress.current_stage] ?? 'processingHeading',
                ),
              })}
            </Text>
          ) : null}
          {isWaitingCards && progress.workflow_status !== 'AWAITING_AI_DECISION' ? (
            <Group justify="space-between" align="center" wrap="wrap">
              <Text size="xs" c="dimmed">
                {isMatching ? t('matchingWaitingCards') : t('reviewWaitingCards')}
              </Text>
              {progress.workflow_status === 'RETRYING_FILES' ? (
                <Text size="xs" c="dimmed">
                  {t('retryFilesHint', {
                    round: progress.file_round ?? 2,
                    max: progress.max_file_rounds ?? 3,
                    done: progress.retry_files_done ?? 0,
                    total: progress.retry_files_total ?? 0,
                  })}
                </Text>
              ) : (progress.files_total ?? 0) > 0 ? (
                <Text size="xs" c="dimmed">
                  {t('processingStageHint', {
                    done: progress.files_done ?? 0,
                    total: progress.files_total ?? 0,
                  })}
                </Text>
              ) : null}
            </Group>
          ) : null}
        </Stack>
      ) : null}

      {progress?.workflow_status === 'AWAITING_AI_DECISION' ? (
        <StatusBanner
          tone="warning"
          title={t('aiDecisionTitle')}
          durationMs={null}
          dismissible={false}
        >
          <Stack gap="sm">
            <Text size="sm">
              {t('aiDecisionDescription', { rounds: progress.ai_provider_rounds })}
            </Text>
            <Group justify="center">
              <Button
                size="xs"
                loading={pendingAction === 'ai'}
                disabled={busy}
                onClick={() => onAIDecision?.('deterministic')}
              >
                {t('aiDecisionDeterministic')}
              </Button>
            </Group>
          </Stack>
        </StatusBanner>
      ) : null}
    </>
  );
}
