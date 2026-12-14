import { useCallback, useRef, type TouchEvent } from 'react';

interface UseHorizontalTouchSwipeOptions {
  enabled?: boolean;
  /** Minimum horizontal delta in px to count as a swipe (default 40). */
  minDistance?: number;
  /**
   * When set, horizontal delta must be at least this multiple of vertical delta
   * (e.g. 1.5 for card navigation).
   */
  dominantHorizontalRatio?: number;
  onSwipeLeft: () => void;
  onSwipeRight: () => void;
}

/** Touch handlers for horizontal swipe gestures (gallery, card prev/next). */
export function useHorizontalTouchSwipe({
  enabled = true,
  minDistance = 40,
  dominantHorizontalRatio,
  onSwipeLeft,
  onSwipeRight,
}: UseHorizontalTouchSwipeOptions) {
  const touchStartRef = useRef<{ x: number; y: number } | null>(null);

  const onTouchStart = useCallback(
    (event: TouchEvent<HTMLElement>) => {
      if (!enabled) {
        return;
      }
      const touch = event.touches[0] ?? event.changedTouches[0];
      if (touch) {
        touchStartRef.current = { x: touch.clientX, y: touch.clientY };
      }
    },
    [enabled],
  );

  const onTouchEnd = useCallback(
    (event: TouchEvent<HTMLElement>) => {
      if (!enabled) {
        return;
      }
      const start = touchStartRef.current;
      touchStartRef.current = null;
      if (!start || event.changedTouches.length !== 1) {
        return;
      }
      const end = event.changedTouches[0];
      const deltaX = end.clientX - start.x;
      const deltaY = end.clientY - start.y;
      if (Math.abs(deltaX) < minDistance) {
        return;
      }
      if (
        dominantHorizontalRatio != null &&
        Math.abs(deltaX) < Math.abs(deltaY) * dominantHorizontalRatio
      ) {
        return;
      }
      if (deltaX < 0) {
        onSwipeLeft();
      } else {
        onSwipeRight();
      }
    },
    [dominantHorizontalRatio, enabled, minDistance, onSwipeLeft, onSwipeRight],
  );

  const onTouchCancel = useCallback(() => {
    touchStartRef.current = null;
  }, []);

  return { onTouchStart, onTouchEnd, onTouchCancel };
}
