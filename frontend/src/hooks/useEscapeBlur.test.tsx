import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { useEscapeBlur } from './useEscapeBlur';

function Harness() {
  useEscapeBlur();
  return (
    <div>
      <input aria-label="Текст" defaultValue="abc" />
      <textarea aria-label="Описание" defaultValue="desc" />
      <select aria-label="Выбор" defaultValue="a">
        <option value="a">A</option>
      </select>
      <input aria-label="Файл" type="file" />
      <input aria-label="Флажок" type="checkbox" />
      <button type="button">Кнопка</button>
      <div aria-label="Редактор" contentEditable suppressContentEditableWarning>
        текст
      </div>
    </div>
  );
}

describe('useEscapeBlur', () => {
  it('снимает фокус с input, textarea, select и contenteditable по Escape', () => {
    render(<Harness />);

    for (const label of ['Текст', 'Описание', 'Выбор']) {
      const field = screen.getByLabelText(label);
      field.focus();
      expect(document.activeElement).toBe(field);
      fireEvent.keyDown(field, { key: 'Escape' });
      expect(document.activeElement).not.toBe(field);
      expect(document.activeElement).toBe(document.body);
    }

    const editable = screen.getByLabelText('Редактор');
    editable.focus();
    expect(document.activeElement).toBe(editable);
    fireEvent.keyDown(editable, { key: 'Escape' });
    expect(document.activeElement).not.toBe(editable);
  });

  it('не трогает фокус на кнопках, файловых и чекбокс-полях', () => {
    render(<Harness />);

    for (const label of ['Файл', 'Флажок']) {
      const field = screen.getByLabelText(label);
      field.focus();
      fireEvent.keyDown(field, { key: 'Escape' });
      expect(document.activeElement).toBe(field);
    }
    const button = screen.getByRole('button');
    button.focus();
    fireEvent.keyDown(button, { key: 'Escape' });
    expect(document.activeElement).toBe(button);
  });

  it('уважает уже обработанный Escape (defaultPrevented)', () => {
    render(<Harness />);
    const input = screen.getByLabelText('Текст') as HTMLInputElement;
    input.focus();
    // Контекстный обработчик (Select/модалка) уже обработал Esc и пометил событие.
    const handled = new KeyboardEvent('keydown', {
      key: 'Escape',
      bubbles: true,
      cancelable: true,
    });
    handled.preventDefault();
    input.dispatchEvent(handled);
    expect(document.activeElement).toBe(input);
  });

  it('игнорирует другие клавиши и IME-композицию', () => {
    render(<Harness />);
    const input = screen.getByLabelText('Текст') as HTMLInputElement;
    input.focus();
    fireEvent.keyDown(input, { key: 'Enter' });
    expect(document.activeElement).toBe(input);
    fireEvent.keyDown(input, { key: 'Escape', isComposing: true });
    expect(document.activeElement).toBe(input);
  });

  it('снимает обработчик при размонтировании', () => {
    const { unmount } = render(<Harness />);
    const input = screen.getByLabelText('Текст') as HTMLInputElement;
    input.focus();
    unmount();
    expect(() => fireEvent.keyDown(input, { key: 'Escape' })).not.toThrow();
  });

  it('не падает, когда фокус на body', () => {
    render(<Harness />);
    (document.activeElement as HTMLElement | null)?.blur();
    expect(() => fireEvent.keyDown(window, { key: 'Escape' })).not.toThrow();
  });
});
