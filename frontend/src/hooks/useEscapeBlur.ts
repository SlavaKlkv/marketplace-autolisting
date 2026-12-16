import { useEffect } from 'react';

/**
 * Снимает фокус с редактируемых полей по Escape по всему приложению.
 *
 * Обработчик висит на `window` в capture-фазе и снимает фокус, не вызывая
 * `preventDefault()`: React-обработчик Mantine Select/Combobox на самом
 * инпуте успевает закрыть поповер, а модалки, lightbox и пагинация — отменить
 * ввод через уже помеченное событие (`defaultPrevented`).
 */
export function useEscapeBlur(): void {
  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || event.defaultPrevented || event.isComposing) {
        return;
      }
      const active = document.activeElement;
      if (!isEditableElement(active)) {
        return;
      }
      // `preventDefault` здесь не ставим: React-обработчик Mantine Select/Combobox
      // на самом инпуте должен успеть закрыть поповер. Capture-listener на window
      // срабатывает раньше и блюрит поле.
      active.blur();
    };

    window.addEventListener('keydown', handleKeyDown, true);
    return () => window.removeEventListener('keydown', handleKeyDown, true);
  }, []);
}

type NonTextInputType =
  'file' | 'checkbox' | 'radio' | 'button' | 'submit' | 'reset' | 'range' | 'color';

const NON_TEXT_INPUT_TYPES: ReadonlySet<string> = new Set<NonTextInputType>([
  'file',
  'checkbox',
  'radio',
  'button',
  'submit',
  'reset',
  'range',
  'color',
]);

function isEditableElement(element: Element | null): element is HTMLElement {
  if (element instanceof HTMLInputElement) {
    return !NON_TEXT_INPUT_TYPES.has(element.type);
  }
  if (element instanceof HTMLTextAreaElement || element instanceof HTMLSelectElement) {
    return true;
  }
  if (element instanceof HTMLElement) {
    // `isContentEditable` не реализован в jsdom — проверяем и атрибут.
    if (element.isContentEditable || element.getAttribute('contenteditable') === 'true') {
      return true;
    }
  }
  return false;
}
