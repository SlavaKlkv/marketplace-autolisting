import { useEffect, useRef, type RefObject } from 'react';

import { useHorizontalTouchSwipe } from '../../../hooks/useHorizontalTouchSwipe';

interface ProductCardShortcutHandlers {
  isDirty: boolean;
  busy: boolean;
  save: () => void;
  reset: () => void;
}

export function useProductCardTouchNavigation(
  busy: boolean,
  isDirty: boolean,
  onPreviousCard?: () => void,
  onNextCard?: () => void,
) {
  return useHorizontalTouchSwipe({
    enabled: !busy && !isDirty,
    minDistance: 70,
    dominantHorizontalRatio: 1.5,
    onSwipeRight: () => onPreviousCard?.(),
    onSwipeLeft: () => onNextCard?.(),
  });
}

export function useProductCardEditorEffects(
  previewRef: RefObject<HTMLDivElement | null>,
  isDirty: boolean,
  handlers: ProductCardShortcutHandlers,
) {
  const shortcutsRef = useRef(handlers);
  shortcutsRef.current = handlers;

  useEffect(() => {
    if (!isDirty) return;
    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', handleBeforeUnload);
    return () => window.removeEventListener('beforeunload', handleBeforeUnload);
  }, [isDirty]);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      const { isDirty: dirty, busy: isBusy, save, reset } = shortcutsRef.current;
      const isSave = (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's';
      if (isSave) {
        if (dirty && !isBusy) {
          event.preventDefault();
          save();
        }
        return;
      }

      if (event.key === 'Escape') {
        const active = document.activeElement;
        const isInsidePreview =
          active instanceof HTMLElement && previewRef.current?.contains(active);
        const isEditableField =
          active instanceof HTMLInputElement ||
          active instanceof HTMLTextAreaElement ||
          active instanceof HTMLSelectElement;

        if (dirty && !isBusy) {
          // Dirty-форма сбрасывает черновик; превью-поле вдобавок теряет фокус
          // (для полей вне превью расфокус делает глобальный useEscapeBlur).
          reset();
          if (isInsidePreview && isEditableField) {
            event.preventDefault();
            active.blur();
          }
        } else if (isInsidePreview && isEditableField) {
          event.preventDefault();
          active.blur();
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [previewRef]);
}
