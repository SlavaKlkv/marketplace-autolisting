import { Group, Pagination, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

interface ListPaginationProps {
  page: number;
  totalPages: number;
  pageSize: number;
  onChange: (page: number) => void;
  ariaLabel: string;
  size?: 'xs' | 'sm' | 'md' | 'lg' | 'xl';
}

/** Панель пагинации списков в стиле проекта; скрывается, если страница одна. */
export function ListPagination({
  page,
  totalPages,
  pageSize,
  onChange,
  ariaLabel,
  size = 'xs',
}: ListPaginationProps) {
  const { t } = useTranslation();

  if (totalPages <= 1) {
    return null;
  }

  return (
    <Stack gap="xs">
      <Group justify="space-between" align="center" wrap="nowrap" gap="xs">
        <Text size="xs" c="dimmed">
          {t('cardsPaginationLabel', { page, total: totalPages })}
        </Text>
        <Text size="xs" c="dimmed" ta="right">
          {t('cardsPerPageLabel', { perPage: pageSize })}
        </Text>
      </Group>
      <Pagination
        role="navigation"
        total={totalPages}
        value={page}
        onChange={onChange}
        size={size}
        aria-label={ariaLabel}
      />
    </Stack>
  );
}
