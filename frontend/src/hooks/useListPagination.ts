import { useCallback, useEffect, useMemo, useState } from 'react';

export interface ListPaginationState<T> {
  page: number;
  setPage: (page: number) => void;
  totalPages: number;
  pageSize: number;
  setPageSize: (pageSize: number) => void;
  totalItems: number;
  pageItems: T[];
  startIndex: number;
}

/** Клиентская пагинация списка с выбором размера страницы, автосбросом при смене контекста и клэмпом. */
export function useListPagination<T>(
  items: readonly T[],
  initialPageSize: number,
  resetKey?: string | number | null,
): ListPaginationState<T> {
  const [page, setPage] = useState(1);
  const [pageSize, setPageSizeState] = useState(initialPageSize);
  const totalItems = items.length;
  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize));

  useEffect(() => {
    setPage(1);
  }, [resetKey]);

  useEffect(() => {
    if (page > totalPages) {
      setPage(totalPages);
    }
  }, [page, totalPages]);

  const setPageSize = useCallback((nextPageSize: number) => {
    setPageSizeState(nextPageSize);
    setPage(1);
  }, []);

  const startIndex = (page - 1) * pageSize;

  const pageItems = useMemo(
    () => items.slice(startIndex, startIndex + pageSize),
    [items, startIndex, pageSize],
  );

  return { page, setPage, totalPages, pageSize, setPageSize, totalItems, pageItems, startIndex };
}
