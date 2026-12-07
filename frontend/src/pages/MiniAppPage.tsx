import { useCallback } from 'react';
import { Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import { bulkReviewCards, type MetaPayload } from '../api/client';
import { CardDetailSection } from '../components/sections/CardDetailSection';
import { JobReviewSection } from '../components/sections/JobReviewSection';
import { MiniAppUploadSection } from '../components/sections/MiniAppUploadSection';
import { useCardDetail } from '../hooks/useCardDetail';
import { useFileUpload } from '../hooks/useFileUpload';
import { useJobWorkspace } from '../hooks/useJobWorkspace';
import { useVersionedCardAction } from '../hooks/useVersionedCardAction';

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

  const workspace = useJobWorkspace();
  const upload = useFileUpload();

  const {
    cardDetail,
    locale,
    setLocale,
    activeLocale,
    guard,
    requestText,
    setRequestText,
    clarificationAnswers,
    setClarificationAnswer,
    clearClarificationAnswer,
    reloadCardDetail,
    loadError,
  } = useCardDetail(workspace.activeCardId);

  const { refreshJobData } = workspace;
  const refreshJob = useCallback(async () => {
    await refreshJobData();
  }, [refreshJobData]);

  const reloadCard = useCallback(async () => {
    await reloadCardDetail();
  }, [reloadCardDetail]);

  const actions = useVersionedCardAction({ refreshJob, reloadCard });

  const handleUpload = () => {
    void upload
      .submitUpload(async (jobId, count) => {
        workspace.setJobInput(jobId);
        await workspace.loadJob(jobId);
        actions.setStatus(t('uploadSuccess', { jobId, count }));
      })
      .catch((error: unknown) => {
        actions.setStatus(error instanceof Error ? error.message : t('uploadFailed'));
      });
  };

  const handleLoadJob = () => {
    void workspace.loadJob(workspace.jobInput).catch((error: unknown) => {
      actions.setStatus(error instanceof Error ? error.message : t('uploadFailed'));
    });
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

  const busy = upload.busy || actions.busy;

  return (
    <Stack gap="md">
      <MiniAppUploadSection
        formats={formats}
        limits={limits}
        files={upload.files}
        onFilesChange={upload.setFiles}
        instructions={upload.instructions}
        onInstructionsChange={upload.setInstructions}
        busy={busy}
        onSubmit={handleUpload}
      />

      <JobReviewSection
        jobInput={workspace.jobInput}
        onJobInputChange={workspace.setJobInput}
        onLoadJob={handleLoadJob}
        progress={workspace.progress}
        cards={workspace.cards}
        selectedIds={workspace.selectedIds}
        onToggleSelection={workspace.toggleCardSelection}
        activeCardId={workspace.activeCardId}
        onOpenCard={workspace.setActiveCardId}
        busy={busy}
        onBulkReview={handleBulkReview}
      />

      {cardDetail && guard ? (
        <CardDetailSection
          cardDetail={cardDetail}
          guard={guard}
          locale={locale}
          onLocaleChange={setLocale}
          activeLocale={activeLocale}
          busy={busy}
          clarificationAnswers={clarificationAnswers}
          onClarificationAnswerChange={setClarificationAnswer}
          onClarificationAnswerClear={clearClarificationAnswer}
          requestText={requestText}
          onRequestTextChange={setRequestText}
          onCardAction={actions.runCardAction}
        />
      ) : null}

      {actions.status || loadError ? (
        <Text size="sm" c="dimmed">
          {actions.status ?? loadError}
        </Text>
      ) : null}
    </Stack>
  );
}
