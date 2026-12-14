import { useCallback, useEffect, useRef, useState } from 'react';

export function useAdminJobTabsScroll(jobId: string | null) {
  const tabsListRef = useRef<HTMLDivElement | null>(null);
  const [tabsScroll, setTabsScroll] = useState({ canScrollLeft: false, canScrollRight: false });

  const updateTabsScrollState = useCallback(() => {
    const el = tabsListRef.current;
    if (!el) {
      return;
    }
    const maxScrollLeft = el.scrollWidth - el.clientWidth;
    const canScrollLeft = el.scrollLeft > 2;
    const canScrollRight = maxScrollLeft - el.scrollLeft > 2;
    setTabsScroll((prev) =>
      prev.canScrollLeft === canScrollLeft && prev.canScrollRight === canScrollRight
        ? prev
        : { canScrollLeft, canScrollRight },
    );
  }, []);

  useEffect(() => {
    const el = tabsListRef.current;
    if (!el) {
      return;
    }
    updateTabsScrollState();
    el.addEventListener('scroll', updateTabsScrollState, { passive: true });
    window.addEventListener('resize', updateTabsScrollState);
    const resizeObserver =
      typeof ResizeObserver !== 'undefined' ? new ResizeObserver(updateTabsScrollState) : null;
    resizeObserver?.observe(el);
    return () => {
      el.removeEventListener('scroll', updateTabsScrollState);
      window.removeEventListener('resize', updateTabsScrollState);
      resizeObserver?.disconnect();
    };
  }, [updateTabsScrollState, jobId]);

  const scrollTabsBy = useCallback((direction: -1 | 1) => {
    const el = tabsListRef.current;
    if (!el) {
      return;
    }
    const delta = direction * Math.max(120, Math.round(el.clientWidth * 0.65));
    if (typeof el.scrollBy === 'function') {
      el.scrollBy({ left: delta, behavior: 'smooth' });
    } else {
      el.scrollLeft += delta;
    }
  }, []);

  return { tabsListRef, tabsScroll, scrollTabsBy };
}
