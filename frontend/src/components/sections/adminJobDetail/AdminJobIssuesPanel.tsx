import { Badge, Group, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { AdminJobDetail } from '../../../api/client';
import { getStatusColor } from '../../../utils/statusLabels';
import { ListPagination } from '../../ListPagination';
import { useListPagination } from '../../../hooks/useListPagination';
import { ISSUES_PER_PAGE } from './formatHelpers';

interface AdminJobIssuesPanelProps {
  issues: AdminJobDetail['issues'];
  jobId: string | null;
}

export function AdminJobIssuesPanel({ issues, jobId }: AdminJobIssuesPanelProps) {
  const { t } = useTranslation();
  const issuesPagination = useListPagination(issues, ISSUES_PER_PAGE, jobId);

  return (
    <div className="mp-surface-subtle" style={{ padding: '14px' }}>
      <Stack gap="xs">
        <Group justify="space-between" align="center">
          <Text fw={600} size="sm">
            {t('adminIssuesHeading')}
          </Text>
          <Badge variant="light" color={issues.length > 0 ? 'red' : 'gray'} size="xs">
            {issues.length}
          </Badge>
        </Group>
        {issues.length === 0 ? (
          <Text size="sm" c="dimmed">
            {t('adminIssuesEmpty')}
          </Text>
        ) : (
          <>
            {issuesPagination.pageItems.map((issue) => (
              <Group key={issue.id} align="flex-start" gap="xs" wrap="wrap">
                <Badge color={getStatusColor(issue.severity)} variant="light" size="xs">
                  {issue.severity}
                </Badge>
                <Text
                  size="sm"
                  c={issue.severity === 'ERROR' ? 'red' : undefined}
                  style={{ flex: 1, minWidth: 0, wordBreak: 'break-word' }}
                >
                  {issue.code}: {issue.message}
                </Text>
              </Group>
            ))}
            <ListPagination
              page={issuesPagination.page}
              totalPages={issuesPagination.totalPages}
              pageSize={issuesPagination.pageSize}
              totalItems={issuesPagination.totalItems}
              onChange={issuesPagination.setPage}
              onPageSizeChange={issuesPagination.setPageSize}
              ariaLabel={t('adminIssuesHeading')}
            />
          </>
        )}
      </Stack>
    </div>
  );
}
