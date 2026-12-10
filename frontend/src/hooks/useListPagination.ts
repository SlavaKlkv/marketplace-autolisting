import { useEffect, useMemo, useState } from 'react';

export interface ListPaginationState<T> {
  page: number;
  setPage: (page: number) => void;
  totalPages: number;
  pageSize: number;
  pageItems: T[];
  startIndex: number;
}

/** Клиентская пагинация списка с автосбросом при смене контекста и клэмпом при сокращении элементов. */
export function useListPagination<T>(
  items: readonly T[],
  pageSize: number,
  resetKey?: string | number | null,
): ListPaginationState<T> {
  const [page, setPage] = useState(1);
  const totalPages = Math.max(1, Math.ceil(items.length / pageSize));

  useEffect(() => {
    setPage(1);
  }, [resetKey]);

  useEffect(() => {
    if (page > totalPages) {
      setPage(totalPages);
    }
  }, [page, totalPages]);

  const startIndex = (page - 1) * pageSize;

  const pageItems = useMemo(
    () => items.slice(startIndex, startIndex + pageSize),
    [items, startIndex, pageSize],
  );

  return { page, setPage, totalPages, pageSize, pageItems, startIndex };
}
