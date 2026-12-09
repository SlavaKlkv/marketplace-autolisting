import type { TFunction } from 'i18next';

export interface StatusMeta {
  label: string;
  description?: string;
  color: 'teal' | 'yellow' | 'red' | 'gray';
}

export function getWorkflowStatusMeta(status: string, t: TFunction): StatusMeta {
  switch (status.toUpperCase()) {
    case 'CREATED':
    case 'PENDING':
    case 'QUEUED':
      return {
        label: t('wfPendingLabel'),
        description: t('wfPendingDesc'),
        color: 'gray',
      };
    case 'PROCESSING':
    case 'RUNNING':
    case 'IN_PROGRESS':
      return {
        label: t('wfProcessingLabel'),
        description: t('wfProcessingDesc'),
        color: 'gray',
      };
    case 'WAITING_USER':
      return {
        label: t('wfWaitingUserLabel'),
        description: t('wfWaitingUserDesc'),
        color: 'yellow',
      };
    case 'COMPLETED':
    case 'SUCCEEDED':
    case 'DONE':
      return {
        label: t('wfCompletedLabel'),
        description: t('wfCompletedDesc'),
        color: 'teal',
      };
    case 'PARTIAL':
      return {
        label: t('wfPartialLabel'),
        description: t('wfPartialDesc'),
        color: 'yellow',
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

export function getStatusColor(status: string): 'teal' | 'yellow' | 'red' | 'gray' {
  switch (status.toUpperCase()) {
    case 'SUCCEEDED':
    case 'COMPLETED':
    case 'OK':
    case 'LINKED':
    case 'CONFIRMED':
      return 'teal';
    case 'FAILED':
    case 'ERROR':
    case 'CRITICAL':
      return 'red';
    case 'PARTIAL':
    case 'WARNING':
    case 'WAITING_USER':
    case 'UNCONFIRMED':
      return 'yellow';
    case 'RUNNING':
    case 'PROCESSING':
    case 'IN_PROGRESS':
      return 'gray';
    default:
      return 'gray';
  }
}
