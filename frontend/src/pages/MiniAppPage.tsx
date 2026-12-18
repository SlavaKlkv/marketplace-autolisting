import { useCallback, useEffect, useRef, useState } from 'react';
import { Button, Group, Stack } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import {
  bulkReviewCards,
  cancelJob,
  isUploadAbortedError,
  pauseJob,
  resumeJob,
  stopJob,
  decideAIFallback,
  mergeCards,
  skipFileRetries,
  type MetaPayload,
} from '../api/client';
import { localizedErrorMessage } from '../api/http';
import { StatusBanner } from '../components/StatusBanner';
import { CardDetailSection } from '../components/sections/CardDetailSection';
import { JobReviewSection } from '../components/sections/JobReviewSection';
import { MiniAppUploadSection } from '../components/sections/MiniAppUploadSection';
import { useCardDetail } from '../hooks/useCardDetail';
import { useFileUpload } from '../hooks/useFileUpload';
import {
  clearMiniAppDeepLinkCard,
  readMiniAppDeepLink,
  useJobWorkspace,
} from '../hooks/useJobWorkspace';
import {
  type MarketplaceReadinessEntry,
  useMarketplacePublishing,
} from '../hooks/useMarketplacePublishing';
import { useVersionedCardAction } from '../hooks/useVersionedCardAction';
import { resolveMiniAppStep } from '../utils/miniAppStep';

interface MiniAppPageProps {
  meta?: MetaPayload;
  isActive?: boolean;
  homeTrigger?: number;
  /** ID загрузки, открываемой из дашборда; каждый переход приходит отдельным объектом. */
  openJobRequest?: { jobId: string; seq: number } | null;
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

export function MiniAppPage({
  meta,
  isActive = true,
  homeTrigger = 0,
  openJobRequest = null,
}: MiniAppPageProps) {
  const { t } = useTranslation();
  const formats = meta?.supported_formats ?? DEFAULT_FORMATS;
  const limits = meta?.limits ?? {
    max_file_size_mib: 256,
    max_task_size_gib: 1,
    max_files_per_task: 20,
    max_pdf_pages: 500,
    multipart_threshold_mib: 20,
  };

  const workspace = useJobWorkspace();
  const upload = useFileUpload(limits);
  const market = useMarketplacePublishing(workspace.jobId, isActive);
  const [uploadError, setUploadError] = useState<unknown | null>(null);
  const [uploadCancelled, setUploadCancelled] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [decidingAI, setDecidingAI] = useState(false);
  const [pendingJobAction, setPendingJobAction] = useState<
    'pause' | 'resume' | 'stop' | 'cancel' | 'skip' | 'ai' | null
  >(null);
  const [loadingJob, setLoadingJob] = useState(false);
  const [forceUploadView, setForceUploadView] = useState(false);
  const lastHomeTriggerRef = useRef(homeTrigger);
  const lastOpenRequestSeqRef = useRef<number | null>(null);
  const deepLinkAppliedRef = useRef(false);

  useEffect(() => {
    if (homeTrigger === lastHomeTriggerRef.current) {
      return;
    }
    lastHomeTriggerRef.current = homeTrigger;
    setUploadError(null);
    setUploadCancelled(false);
    market.setPublishError(null);
    setForceUploadView(false);
    workspace.resetWorkspace();
  }, [homeTrigger, market, workspace]);

  useEffect(() => {
    if (!openJobRequest || openJobRequest.seq === lastOpenRequestSeqRef.current) {
      return;
    }
    lastOpenRequestSeqRef.current = openJobRequest.seq;
    setUploadError(null);
    setForceUploadView(false);
    void workspace.loadJob(openJobRequest.jobId).catch((error: unknown) => {
      setUploadError(error);
    });
  }, [openJobRequest, workspace]);

  useEffect(() => {
    if (!isActive || deepLinkAppliedRef.current || typeof window === 'undefined') {
      return;
    }
    const { jobId, view, cardId } = readMiniAppDeepLink();
    if (!jobId) {
      deepLinkAppliedRef.current = true;
      return;
    }
    deepLinkAppliedRef.current = true;
    if (view === 'upload') {
      setForceUploadView(true);
    }
    void workspace
      .loadJob(jobId)
      .then(() => {
        workspace.rememberJob(jobId);
        if (cardId) {
          workspace.setActiveCardId(cardId);
        }
        // card_id/view одноразовые: после применения убираем их из URL, чтобы перезагрузка
        // не открывала карточку повторно (выглядело как «после экспорта перекинуло в карточку»).
        clearMiniAppDeepLinkCard();
      })
      .catch((error: unknown) => {
        setUploadError(error);
      });
  }, [isActive, workspace]);

  const {
    cardDetail,
    locale,
    setLocale,
    activeLocale,
    translatingLocales,
    guard,
    requestText,
    setRequestText,
    clarificationAnswers,
    setClarificationAnswer,
    clearClarificationAnswer,
    reloadCardDetail,
    loadError,
  } = useCardDetail(workspace.activeCardId);

  const cardDetailContainerRef = useRef<HTMLDivElement | null>(null);
  const hasScrolledOnOpenRef = useRef(false);

  useEffect(() => {
    if (!workspace.activeCardId) {
      hasScrolledOnOpenRef.current = false;
      return;
    }
    if (!cardDetail || cardDetail.card_id !== workspace.activeCardId) {
      return;
    }
    if (hasScrolledOnOpenRef.current) {
      return;
    }
    hasScrolledOnOpenRef.current = true;

    const cardEl = cardDetailContainerRef.current;
    if (!cardEl) {
      window.scrollTo?.({ top: 0 });
      return;
    }

    const header = document.querySelector<HTMLElement>('.mp-shell-header');
    const headerBottom = header ? header.getBoundingClientRect().bottom : 0;
    const cardTop = cardEl.getBoundingClientRect().top + window.scrollY;
    const targetTop = Math.max(0, Math.round(cardTop - headerBottom - 8));
    window.scrollTo?.({ top: targetTop });
  }, [workspace.activeCardId, cardDetail]);

  const { refreshJobData } = workspace;
  const refreshJob = useCallback(async () => {
    await refreshJobData();
  }, [refreshJobData]);

  const reloadCard = useCallback(async () => {
    await reloadCardDetail();
  }, [reloadCardDetail]);

  const actions = useVersionedCardAction({ refreshJob, reloadCard });

  const handleUpload = () => {
    setUploadError(null);
    setUploadCancelled(false);
    const snapshot = [...upload.files];
    const existingJobId =
      forceUploadView || workspace.progress?.workflow_status === 'AWAITING_UPLOAD'
        ? workspace.jobId || undefined
        : undefined;
    void upload
      .submitUpload(
        async (jobId) => {
          workspace.rememberUpload(jobId, snapshot);
          workspace.setJobInput(jobId);
          setForceUploadView(false);
          await workspace.loadJob(jobId);
          upload.setFiles([]);
        },
        { existingJobId },
      )
      .catch((error: unknown) => {
        if (isUploadAbortedError(error)) {
          setUploadCancelled(true);
          return;
        }
        setUploadError(error);
      });
  };

  const handleLoadJobById = (jobId: string) => {
    setUploadError(null);
    setLoadingJob(true);
    void workspace
      .loadJob(jobId)
      .catch((error: unknown) => {
        setUploadError(error);
      })
      .finally(() => setLoadingJob(false));
  };

  const handleBulkReview = (decision: 'APPROVED' | 'REJECTED') => {
    void actions.runCardAction(async () => {
      await bulkReviewCards({
        decision,
        items: workspace.cards
          .filter((card) => workspace.selectedIds.includes(card.card_id))
          .map((card) => ({
            card_id: card.card_id,
            version: card.version,
            fingerprint: card.fingerprint,
          })),
      });
    });
  };

  const handleAfterReview = useCallback(() => {
    // Карточка изменилась (одобрена/отклонена) — старый отчёт готовности больше не актуален.
    if (workspace.activeCardId) {
      market.clearReadiness(workspace.activeCardId);
    }
  }, [market, workspace.activeCardId]);

  const runJobControl = (
    action: 'pause' | 'resume' | 'stop' | 'cancel',
    call: (jobId: string) => Promise<{ workflow_status: string; processing_outcome: string }>,
    onError?: () => void,
  ) => {
    if (!workspace.jobId || cancelling) return;
    setCancelling(true);
    setPendingJobAction(action);
    void call(workspace.jobId)
      .then((job) => {
        workspace.applyWorkflowStatus(job.workflow_status, job.processing_outcome);
        return workspace.refreshJobData();
      })
      .catch((error: unknown) => {
        onError?.();
        setUploadError(error);
      })
      .finally(() => {
        setCancelling(false);
        setPendingJobAction(null);
      });
  };

  const handlePauseProcessing = () => runJobControl('pause', pauseJob);
  const handleResumeProcessing = () => runJobControl('resume', resumeJob);
  const handleStopProcessing = () => runJobControl('stop', stopJob);
  const handleCancelProcessing = () =>
    runJobControl(
      'cancel',
      (jobId) =>
        cancelJob(jobId).then((job) => ({
          ...job,
          processing_outcome: job.processing_outcome || 'CANCELLED',
        })),
      // Таймаут / сеть: всё равно пробуем обновить статус — Redis-флаг мог успеть встать.
      () => {
        void workspace.refreshJobData();
      },
    );

  const handleSkipFileRetries = () => {
    if (!workspace.jobId || cancelling) return;
    setCancelling(true);
    setPendingJobAction('skip');
    void skipFileRetries(workspace.jobId)
      .then(() => workspace.refreshJobData())
      .catch((error: unknown) => setUploadError(error))
      .finally(() => {
        setCancelling(false);
        setPendingJobAction(null);
      });
  };

  const handleAIDecision = (decision: 'retry_ai' | 'deterministic') => {
    if (!workspace.jobId || decidingAI) return;
    setDecidingAI(true);
    setPendingJobAction('ai');
    void decideAIFallback(workspace.jobId, decision)
      .then(() => workspace.refreshJobData())
      .catch((error: unknown) => setUploadError(error))
      .finally(() => {
        setDecidingAI(false);
        setPendingJobAction(null);
      });
  };

  const busy = upload.busy || actions.busy || cancelling || decidingAI || loadingJob;
  const activeCardIndex = workspace.cards.findIndex(
    (card) => card.card_id === workspace.activeCardId,
  );
  const openCard = useCallback(
    (cardId: string) => {
      clearMiniAppDeepLinkCard();
      workspace.setActiveCardId(cardId);
    },
    [workspace],
  );

  const navigateCard = (direction: -1 | 1) => {
    const total = workspace.cards.length;
    if (busy || activeCardIndex < 0 || total <= 1) {
      return;
    }
    const nextIndex = (activeCardIndex + direction + total) % total;
    const nextCard = workspace.cards[nextIndex];
    if (nextCard) {
      clearMiniAppDeepLinkCard();
      workspace.setActiveCardId(nextCard.card_id);
    }
  };

  // Уходя с карточки, помечаем показанный отчёт готовности как просмотренный,
  // чтобы возврат назад не всплывал его повторно.
  const acknowledgeReadiness = market.acknowledgeReadiness;
  const prevActiveCardIdRef = useRef<string | null>(workspace.activeCardId);
  useEffect(() => {
    const previous = prevActiveCardIdRef.current;
    if (previous && previous !== workspace.activeCardId) {
      acknowledgeReadiness(previous);
    }
    prevActiveCardIdRef.current = workspace.activeCardId;
  }, [acknowledgeReadiness, workspace.activeCardId]);

  // Отчёт готовности показываем, только пока он посчитан для текущей версии карточки.
  const readinessEntry: MarketplaceReadinessEntry | null = cardDetail
    ? (market.readinessByCard[cardDetail.card_id] ?? null)
    : null;
  const readinessForActiveCard =
    readinessEntry &&
    !readinessEntry.acknowledged &&
    (readinessEntry.version === null || readinessEntry.version === cardDetail?.version) &&
    (readinessEntry.fingerprint === null || readinessEntry.fingerprint === cardDetail?.fingerprint)
      ? readinessEntry.report
      : null;

  const currentStep = resolveMiniAppStep({
    progress: workspace.progress,
    cardsCount: workspace.cards.length,
    forceUploadView,
  });

  const steps = [
    { num: 1, label: t('stepUpload') },
    { num: 2, label: t('stepProcessing') },
    { num: 3, label: t('stepReview') },
  ];

  const errorMessage = uploadError
    ? localizedErrorMessage(uploadError, 'uploadFailed')
    : (loadError ?? market.publishError);

  return (
    <Stack gap="md">
      <Group gap="xs" wrap="wrap" role="list" aria-label={t('navMiniApp')}>
        {steps.map((step) => {
          const state =
            step.num < currentStep ? 'done' : step.num === currentStep ? 'active' : 'upcoming';
          return (
            <div key={step.num} className="mp-step-chip" data-state={state} role="listitem">
              <span className="mp-step-num">{step.num < currentStep ? '✓' : step.num}</span>
              <span>{step.label}</span>
            </div>
          );
        })}
      </Group>

      {errorMessage ? (
        <StatusBanner
          message={errorMessage}
          tone="error"
          onDismiss={() => {
            setUploadError(null);
            market.setPublishError(null);
          }}
        />
      ) : null}

      {uploadCancelled ? (
        <StatusBanner
          message={t('uploadCancelled')}
          tone="neutral"
          onDismiss={() => setUploadCancelled(false)}
        />
      ) : null}

      {actions.status ? (
        <StatusBanner
          message={actions.status}
          tone={actions.statusTone}
          onDismiss={() => actions.setStatus()}
        />
      ) : null}

      {currentStep === 1 ? (
        <MiniAppUploadSection
          formats={formats}
          limits={limits}
          files={upload.files}
          onFilesChange={upload.setFiles}
          instructions={upload.instructions}
          onInstructionsChange={upload.setInstructions}
          busy={busy}
          uploading={upload.busy}
          loadingJob={loadingJob}
          onSubmit={handleUpload}
          onCancelUpload={upload.cancelUpload}
          recentUploads={workspace.recentUploads}
          onOpenRecent={handleLoadJobById}
          jobInput={workspace.jobInput}
          onJobInputChange={workspace.setJobInput}
          onLoadJob={() => handleLoadJobById(workspace.jobInput)}
        />
      ) : workspace.activeCardId && cardDetail && guard ? (
        <Stack gap="md">
          <Group justify="flex-start">
            <Button
              variant="subtle"
              color="gray"
              size="sm"
              onClick={() => {
                clearMiniAppDeepLinkCard();
                workspace.setActiveCardId(null);
              }}
            >
              ← {t('backToCatalog')}
            </Button>
          </Group>
          <div ref={cardDetailContainerRef}>
            <CardDetailSection
              cardDetail={cardDetail}
              otherCards={workspace.cards.filter((card) => card.card_id !== cardDetail.card_id)}
              onMergeCards={async (targetCardId) => {
                try {
                  await mergeCards(cardDetail.card_id, targetCardId);
                  clearMiniAppDeepLinkCard();
                  workspace.setActiveCardId(null);
                  await workspace.refreshJobData();
                  workspace.setActiveCardId(targetCardId);
                } catch (error) {
                  setUploadError(error);
                }
              }}
              guard={guard}
              locale={locale}
              onLocaleChange={setLocale}
              activeLocale={activeLocale}
              translatingLocales={translatingLocales}
              busy={busy}
              clarificationAnswers={clarificationAnswers}
              onClarificationAnswerChange={setClarificationAnswer}
              onClarificationAnswerClear={clearClarificationAnswer}
              requestText={requestText}
              onRequestTextChange={setRequestText}
              onCardAction={actions.runCardAction}
              onAfterReview={handleAfterReview}
              onPreviousCard={
                activeCardIndex >= 0 && workspace.cards.length > 1
                  ? () => navigateCard(-1)
                  : undefined
              }
              onNextCard={
                activeCardIndex >= 0 && workspace.cards.length > 1
                  ? () => navigateCard(1)
                  : undefined
              }
              cardPosition={activeCardIndex >= 0 ? activeCardIndex + 1 : undefined}
              cardsTotal={workspace.cards.length > 0 ? workspace.cards.length : undefined}
              marketplaceStatus={market.marketplaceStatus}
              marketplacePublication={market.publicationsByCard[cardDetail.card_id] ?? null}
              marketplaceReadiness={readinessForActiveCard}
              onMarketplaceReadinessDismiss={() => market.acknowledgeReadiness(cardDetail.card_id)}
              onCheckMarketplaceReadiness={() =>
                void market.checkReadiness(cardDetail.card_id, guard)
              }
              onPublishToMarketplace={() => void market.publishSingle(cardDetail.card_id)}
              onRefreshMarketplacePublication={() =>
                void market.refreshPublication(cardDetail.card_id)
              }
              checkingMarketplaceReadiness={market.checkingReadiness}
              publishingToMarketplace={market.publishingSingleId === cardDetail.card_id}
              refreshingMarketplacePublication={market.refreshingId === cardDetail.card_id}
            />
          </div>
        </Stack>
      ) : (
        <Stack gap="md">
          <Group justify="flex-start">
            <Button
              variant="subtle"
              color="gray"
              size="sm"
              disabled={busy}
              onClick={() => {
                setUploadError(null);
                market.setPublishError(null);
                workspace.resetWorkspace();
              }}
            >
              ← {t('backToUpload')}
            </Button>
          </Group>
          <JobReviewSection
            cards={workspace.cards}
            selectedIds={workspace.selectedIds}
            onToggleSelection={workspace.toggleCardSelection}
            onToggleAllSelection={workspace.toggleAllSelection}
            activeCardId={workspace.activeCardId}
            onOpenCard={openCard}
            busy={busy}
            onBulkReview={handleBulkReview}
            onPauseProcessing={handlePauseProcessing}
            onResumeProcessing={handleResumeProcessing}
            onStopProcessing={handleStopProcessing}
            onCancelProcessing={handleCancelProcessing}
            onSkipFileRetries={handleSkipFileRetries}
            onAIDecision={handleAIDecision}
            pendingAction={pendingJobAction}
            marketplaceStatus={market.marketplaceStatus}
            publicationsByCard={market.publicationsByCard}
            bulkPublishSummary={market.bulkSummary}
            onBulkPublish={() => void market.bulkPublish(workspace.selectedIds)}
            onDismissPublishSummary={() => market.setBulkSummary(null)}
            bulkPublishing={market.bulkPublishing}
            onJobUpdated={() => void workspace.refreshJobData()}
          />
        </Stack>
      )}
    </Stack>
  );
}
