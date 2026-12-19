/** Публичный фасад API: реэкспорт модулей для минимального churn импортов. */

export { ApiError, UploadAbortedError, isUploadAbortedError } from './http';

export type { SystemLimits, MetaPayload } from './meta';
export { fetchMeta } from './meta';

export type { JobPayload, JobProgress, QualityReport } from './jobs';
export {
  cancelJob,
  pauseJob,
  resumeJob,
  stopJob,
  createJob,
  confirmJobUploads,
  decideAIFallback,
  fetchJobProgress,
  fetchQualityReport,
  skipFileRetries,
  updateJobInstructions,
} from './jobs';

export type {
  ExportCreateRequest,
  ExportArtifact,
  ExportCreateResponse,
  ExportDownloadResponse,
} from './exports';
export { createExport, fetchExports, getExportDownloadUrl } from './exports';

export type { UploadSessionPayload } from './uploads';
export { createUploadSession, completeUpload, uploadFileForSession } from './uploads';

export type {
  CardLocaleCode,
  CardSummary,
  CardLocale,
  FieldReviewItem,
  CardMedia,
  Clarification,
  ReadinessReport,
  CardDetail,
  EditResult,
  VersionGuard,
  CardVersion,
  FxRatesResponse,
  FxRefreshResponse,
} from './cards';
export {
  fetchCards,
  fetchCard,
  reviewCard,
  bulkReviewCards,
  editCard,
  uploadCardMedia,
  deleteCardMedia,
  moveCardMedia,
  mergeCards,
  ALL_REGENERATABLE_CARD_FIELDS,
  regenerateCard,
  type RegeneratableCardField,
  decideFieldReview,
  acceptSuitableCandidates,
  answerClarification,
  sendUserRequest,
  fetchCardVersions,
  restoreCardVersion,
  ensureCardLocale,
  fetchFxRates,
  refreshJobFxSnapshot,
} from './cards';

export type {
  AdminJobRow,
  AdminStageRun,
  AdminIssue,
  AdminJobDetail,
  AdminEvidence,
  AdminPrice,
  AdminPageRow,
  AdminBlock,
  AdminAuth,
} from './admin';
export {
  fetchAdminJobs,
  fetchAdminJob,
  fetchAdminEvidence,
  fetchAdminPrices,
  fetchAdminPages,
  fetchAdminBlocks,
  restartFailedScope,
  restoreAdminJob,
} from './admin';
export type {
  AdminJobPage,
  AdminJobsArchivedMode,
  AdminJobsQuery,
  AdminJobsSortField,
  AdminJobsSortOrder,
} from './admin';

export type {
  MarketplaceStatus,
  MarketplacePublicationStatus,
  MarketplaceReadinessIssue,
  MarketplaceReadinessReport,
  CardPublicationSummary,
  BulkPublishResponse,
} from './marketplace';
export {
  getMarketplaceStatus,
  getJobPublications,
  checkCardReadiness,
  publishCard,
  publishCardsBulk,
  refreshCardPublication,
} from './marketplace';
