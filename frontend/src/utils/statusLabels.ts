import type { TFunction } from 'i18next';

interface StatusMeta {
  label: string;
  description?: string;
  color: 'teal' | 'yellow' | 'red' | 'gray';
}

export function getWorkflowStatusMeta(status: string, t: TFunction): StatusMeta {
  switch (status.toUpperCase()) {
    case 'DRAFT':
    case 'AWAITING_UPLOAD':
      return {
        label: t('wfAwaitingUploadLabel'),
        description: t('wfPendingDesc'),
        color: 'gray',
      };
    case 'CREATED':
    case 'PENDING':
    case 'QUEUED':
      return {
        label: t('wfPendingLabel'),
        description: t('wfPendingDesc'),
        color: 'gray',
      };
    case 'SCANNING':
      return {
        label: t('wfScanningLabel'),
        description: t('wfProcessingDesc'),
        color: 'gray',
      };
    case 'PROCESSING':
    case 'RETRYING_FILES':
    case 'RUNNING':
    case 'IN_PROGRESS':
      return {
        label: t('wfProcessingLabel'),
        description: t('wfProcessingDesc'),
        color: 'gray',
      };
    case 'MATCHING':
      return { label: t('matchingProducts'), description: t('matchingProducts'), color: 'gray' };
    case 'WEB_ENRICHMENT':
      return { label: t('webEnrichment'), description: t('webEnrichment'), color: 'gray' };
    case 'GENERATING_CARDS':
      return { label: t('cardProgress'), description: t('cardProgress'), color: 'gray' };
    case 'PAUSED':
      return {
        label: t('wfPausedLabel'),
        description: t('wfPausedDesc'),
        color: 'yellow',
      };
    case 'AWAITING_CLARIFICATION':
    case 'WAITING_USER':
      return {
        label: t('wfWaitingUserLabel'),
        description: t('wfWaitingUserDesc'),
        color: 'yellow',
      };
    case 'AWAITING_AI_DECISION':
      return {
        label: t('aiDecisionTitle'),
        description: t('aiDecisionShort'),
        color: 'yellow',
      };
    case 'READY_FOR_REVIEW':
    case 'COMPLETED':
    case 'SUCCEEDED':
      return {
        label: t('wfCompletedLabel'),
        description: t('wfCompletedDesc'),
        color: 'teal',
      };
    case 'PARTIALLY_APPROVED':
    case 'PARTIAL':
      return {
        label: t('wfPartialLabel'),
        description: t('wfPartialDesc'),
        color: 'yellow',
      };
    case 'APPROVED':
      return {
        label: t('wfApprovedLabel'),
        description: t('wfCompletedDesc'),
        color: 'teal',
      };
    case 'EXPORTING':
      return {
        label: t('wfExportingLabel'),
        description: t('wfProcessingDesc'),
        color: 'gray',
      };
    case 'DONE':
      return {
        label: t('wfDoneLabel'),
        description: t('wfCompletedDesc'),
        color: 'teal',
      };
    case 'FAILED':
      return {
        label: t('wfFailedLabel'),
        description: t('wfFailedDesc'),
        color: 'red',
      };
    case 'CANCELLED':
      return {
        label: t('wfCancelledLabel'),
        description: t('wfCancelledDesc'),
        color: 'gray',
      };
    default:
      return {
        label: t('wfProcessingLabel'),
        description: t('wfProcessingDesc'),
        color: 'gray',
      };
  }
}

export function getApprovalStatusMeta(status: string, t: TFunction): StatusMeta {
  switch (status.toUpperCase()) {
    case 'APPROVED':
      return { label: t('cardStatusApproved'), color: 'teal' };
    case 'REJECTED':
      return { label: t('cardStatusRejected'), color: 'red' };
    default:
      return { label: t('cardStatusPending'), color: 'yellow' };
  }
}

export function getPublicationStatusMeta(status: string, t: TFunction): StatusMeta {
  switch (status.toUpperCase()) {
    case 'PUBLISHED':
      return { label: t('marketStatusPublished'), color: 'teal' };
    case 'UNCONFIRMED':
      return { label: t('marketStatusUnconfirmed'), color: 'yellow' };
    case 'SUBMITTED':
      return { label: t('marketStatusSubmitted'), color: 'gray' };
    case 'FAILED':
      return { label: t('marketStatusFailed'), color: 'red' };
    default:
      return { label: t('marketStatusNotSubmitted'), color: 'gray' };
  }
}

export function getStatusColor(status: string): 'teal' | 'yellow' | 'red' | 'gray' {
  switch (status.toUpperCase()) {
    case 'SUCCEEDED':
    case 'COMPLETED':
    case 'READY_FOR_REVIEW':
    case 'APPROVED':
    case 'DONE':
    case 'OK':
    case 'LINKED':
    case 'CONFIRMED':
      return 'teal';
    case 'FAILED':
    case 'ERROR':
    case 'CRITICAL':
      return 'red';
    case 'PARTIAL':
    case 'PARTIALLY_APPROVED':
    case 'COMPLETED_WITH_ERRORS':
    case 'WARNING':
    case 'WAITING_USER':
    case 'AWAITING_CLARIFICATION':
    case 'UNCONFIRMED':
      return 'yellow';
    case 'RUNNING':
    case 'PROCESSING':
    case 'RETRYING_FILES':
    case 'IN_PROGRESS':
      return 'gray';
    default:
      return 'gray';
  }
}
