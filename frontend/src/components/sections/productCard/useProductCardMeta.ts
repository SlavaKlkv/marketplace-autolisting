import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';

import { fetchMeta } from '../../../api/meta';

export function useProductCardMeta() {
  const { data: meta } = useQuery({ queryKey: ['meta'], queryFn: fetchMeta });
  const currencyOptions = useMemo(
    () => (meta?.currencies ?? []).map((item) => item.code),
    [meta?.currencies],
  );
  const minorUnitsByCode = useMemo(() => {
    const map: Record<string, number> = {};
    for (const item of meta?.currencies ?? []) {
      map[item.code] = item.minor_units;
    }
    return map;
  }, [meta?.currencies]);
  return { currencyOptions, minorUnitsByCode };
}
