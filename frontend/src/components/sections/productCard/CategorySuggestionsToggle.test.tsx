import { fireEvent, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../../../test-utils';
import type { CategorySuggestionItem } from './categorySuggestions';
import { CategorySuggestionsToggle } from './CategorySuggestionsToggle';

const suggestions: CategorySuggestionItem[] = [
  {
    code: 'EXTERNAL_WEB',
    path: 'Электроника / Смартфоны',
    origin: 'EXTERNAL_WEB',
    source_domain: 'shop-a.example',
  },
  {
    code: 'GENERATED',
    path: 'Электроника / Гаджеты / Смартфоны',
    origin: 'GENERATED',
    source_domain: null,
  },
];

describe('CategorySuggestionsToggle', () => {
  it('по умолчанию скрывает варианты и показывает кнопку со счётчиком', () => {
    renderWithProviders(
      <CategorySuggestionsToggle
        suggestions={suggestions}
        selectedPath=""
        busy={false}
        onSelect={() => undefined}
      />,
    );

    const toggle = screen.getByRole('button', { name: /Варианты \(2\)/ });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    // Collapse держит варианты в DOM, но помечает их скрытыми.
    expect(
      screen.getByText('Электроника / Смартфоны').closest('[aria-hidden="true"]'),
    ).not.toBeNull();
  });

  it('раскрывает варианты с источником происхождения и выбирает путь', () => {
    const onSelect = vi.fn();
    renderWithProviders(
      <CategorySuggestionsToggle
        suggestions={suggestions}
        selectedPath="Электроника / Смартфоны"
        busy={false}
        onSelect={onSelect}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: /Варианты \(2\)/ }));

    expect(screen.getByRole('button', { name: /Скрыть варианты/ })).toHaveAttribute(
      'aria-expanded',
      'true',
    );
    expect(screen.getByText('Найдено в сети')).toBeTruthy();
    expect(screen.getByText('источник: shop-a.example')).toBeTruthy();
    expect(screen.getByText('Сгенерировано ИИ')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: /Электроника \/ Гаджеты \/ Смартфоны/ }));
    expect(onSelect).toHaveBeenCalledWith('Электроника / Гаджеты / Смартфоны', 'GENERATED');
    expect(screen.getByRole('button', { name: /Варианты \(2\)/ })).toHaveAttribute(
      'aria-expanded',
      'false',
    );
  });

  it('ничего не рендерит без вариантов', () => {
    renderWithProviders(
      <CategorySuggestionsToggle
        suggestions={[]}
        selectedPath=""
        busy={false}
        onSelect={() => undefined}
      />,
    );

    expect(screen.queryByRole('button')).toBeNull();
  });
});
