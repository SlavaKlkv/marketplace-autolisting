import { renderHook } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { useHorizontalTouchSwipe } from './useHorizontalTouchSwipe';

function touchEnd(clientX: number, clientY = 0) {
  return {
    changedTouches: [{ clientX, clientY }],
  } as unknown as React.TouchEvent<HTMLElement>;
}

function touchStart(clientX: number, clientY = 0) {
  return {
    touches: [{ clientX, clientY }],
    changedTouches: [],
  } as unknown as React.TouchEvent<HTMLElement>;
}

describe('useHorizontalTouchSwipe', () => {
  it('calls onSwipeLeft when horizontal delta exceeds threshold', () => {
    const onSwipeLeft = vi.fn();
    const onSwipeRight = vi.fn();
    const { result } = renderHook(() =>
      useHorizontalTouchSwipe({ onSwipeLeft, onSwipeRight, minDistance: 40 }),
    );

    result.current.onTouchStart(touchStart(100));
    result.current.onTouchEnd(touchEnd(30));

    expect(onSwipeLeft).toHaveBeenCalledOnce();
    expect(onSwipeRight).not.toHaveBeenCalled();
  });

  it('ignores swipe when vertical movement dominates', () => {
    const onSwipeLeft = vi.fn();
    const onSwipeRight = vi.fn();
    const { result } = renderHook(() =>
      useHorizontalTouchSwipe({
        onSwipeLeft,
        onSwipeRight,
        minDistance: 70,
        dominantHorizontalRatio: 1.5,
      }),
    );

    result.current.onTouchStart(touchStart(100, 0));
    result.current.onTouchEnd(touchEnd(200, 100));

    expect(onSwipeLeft).not.toHaveBeenCalled();
    expect(onSwipeRight).not.toHaveBeenCalled();
  });
});
