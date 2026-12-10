/** Публичный фасад API: реэкспорт модулей для минимального churn импортов. */

export { ApiError } from './http';

export type { SystemLimits, MetaPayload } from './meta';
export { fetchMeta } from './meta';

export type { JobPayload, JobProgress, QualityReport } from './jobs';
export { createJob, fetchJobProgress, fetchQualityReport } from './jobs';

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
} from './cards';
export {
  fetchCards,
  fetchCard,
  reviewCard,
  bulkReviewCards,
  editCard,
  uploadCardMedia,
  deleteCardMedia,
  regenerateCard,
  decideFieldReview,
  acceptSuitableCandidates,
  answerClarification,
  sendUserRequest,
} from './cards';

export type {
  AdminJobRow,
  AdminStageRun,
  AdminIssue,
  AdminJobDetail,
  AdminEvidence,
  AdminPrice,
  AdminAuth,
} from './admin';
export {
  fetchAdminJobs,
  fetchAdminJob,
  fetchAdminEvidence,
  fetchAdminPrices,
  restartFailedScope,
} from './admin';

export type {
  EbayStatus,
  EbayPublicationStatus,
  EbayReadinessIssue,
  EbayReadinessReport,
  CardPublicationSummary,
  BulkPublishResponse,
} from './marketplace';
export {
  getEbayStatus,
  getEbayConsentUrl,
  getJobEbayPublications,
  checkCardEbayReadiness,
  publishCardToEbay,
  publishCardsBulkToEbay,
  refreshCardEbayPublication,
} from './marketplace';
