import { useState } from 'react';
import { cleanup, fireEvent, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../test-utils';
import {
  buildPaginationItems,
  type PaginationItem,
  sanitizePaginationPageInput,
} from '../utils/pagination';
import { ListPagination } from './ListPagination';

afterEach(() => {
  cleanup();
});

function itemLabels(items: PaginationItem[]): Array<number | string> {
  return items.map((item) => {
    if (item.type === 'edge' || item.type === 'page' || item.type === 'current') {
      return item.page;
    }
    if (item.type === 'prev') return '<';
    return '>';
  });
}

function openPageJump(page = 8, totalPages = 15, pageSize = 10) {
  const onChange = vi.fn();
  renderWithProviders(
    <ListPagination
      page={page}
      totalPages={totalPages}
      pageSize={pageSize}
      onChange={onChange}
      ariaLabel="Список товаров"
    />,
  );
  fireEvent.click(screen.getByRole('button', { name: `Страница ${page}. Ввести номер страницы` }));
  const input = screen.getByRole('textbox', {
    name: `Номер страницы от 1 до ${totalPages}`,
  }) as HTMLInputElement;
  return { onChange, input };
}

describe('buildPaginationItems', () => {
  it('обрабатывает граничные значения 0, 1 и клэмп current', () => {
    expect(buildPaginationItems(1, 0)).toEqual([]);
    expect(buildPaginationItems(1, -2)).toEqual([]);
    expect(itemLabels(buildPaginationItems(1, 1))).toEqual([1]);
    expect(buildPaginationItems(-3, 5)[0]).toEqual({ type: 'current', page: 1 });
    expect(buildPaginationItems(99, 5)[4]).toEqual({ type: 'current', page: 5 });
    expect(buildPaginationItems(99, 12)[4]).toEqual({ type: 'current', page: 12 });
  });

  it('1–5 страниц: только номера', () => {
    expect(itemLabels(buildPaginationItems(1, 3))).toEqual([1, 2, 3]);
    expect(itemLabels(buildPaginationItems(3, 5))).toEqual([1, 2, 3, 4, 5]);
  });

  it('от 5 страниц: всегда ровно 5 элементов', () => {
    for (let total = 5; total <= 20; total += 1) {
      for (let current = 1; current <= total; current += 1) {
        expect(buildPaginationItems(current, total), `${current}/${total}`).toHaveLength(5);
      }
    }
  });

  it('6+ страниц: первая и последняя всегда видны по краям', () => {
    expect(itemLabels(buildPaginationItems(1, 6))).toEqual([1, '<', 2, '>', 6]);
    expect(itemLabels(buildPaginationItems(3, 6))).toEqual([1, '<', 3, '>', 6]);
    expect(itemLabels(buildPaginationItems(4, 15))).toEqual([1, '<', 4, '>', 15]);
  });

  it('6+ на последней: центр предпоследняя, текущая справа', () => {
    expect(itemLabels(buildPaginationItems(6, 6))).toEqual([1, '<', 5, '>', 6]);
    expect(itemLabels(buildPaginationItems(15, 15))).toEqual([1, '<', 14, '>', 15]);
    const last = buildPaginationItems(15, 15);
    expect(last[2]).toEqual({ type: 'page', page: 14 });
    expect(last[4]).toEqual({ type: 'current', page: 15 });
  });

  it('6+ в середине: края 1 и T, текущая в центре', () => {
    expect(itemLabels(buildPaginationItems(5, 6))).toEqual([1, '<', 5, '>', 6]);
    expect(itemLabels(buildPaginationItems(5, 9))).toEqual([1, '<', 5, '>', 9]);
    expect(itemLabels(buildPaginationItems(8, 15))).toEqual([1, '<', 8, '>', 15]);
    expect(itemLabels(buildPaginationItems(14, 15))).toEqual([1, '<', 14, '>', 15]);
  });
});

describe('sanitizePaginationPageInput', () => {
  it('оставляет только цифры и режет по длине maxDigits', () => {
    expect(sanitizePaginationPageInput('12a3', 2)).toBe('12');
    expect(sanitizePaginationPageInput('9999', 2)).toBe('99');
    expect(sanitizePaginationPageInput('15', 2)).toBe('15');
  });

  it('заменяет ведущий 0 следующей цифрой', () => {
    expect(sanitizePaginationPageInput('05', 2)).toBe('5');
    expect(sanitizePaginationPageInput('0', 2)).toBe('0');
    expect(sanitizePaginationPageInput('007', 3)).toBe('7');
  });
});

describe('ListPagination', () => {
  it('скрывается при totalPages <= 1', () => {
    const { container } = renderWithProviders(
      <ListPagination
        page={1}
        totalPages={1}
        pageSize={10}
        onChange={vi.fn()}
        ariaLabel="Список товаров"
      />,
    );
    expect(container.querySelector('nav')).toBeNull();
  });

  it('на <= 5 страницах показывает все номера без шевронов и без ввода', () => {
    const onChange = vi.fn();
    const onPageSizeChange = vi.fn();
    renderWithProviders(
      <ListPagination
        page={1}
        totalPages={3}
        pageSize={10}
        totalItems={25}
        onChange={onChange}
        onPageSizeChange={onPageSizeChange}
        ariaLabel="Список товаров"
      />,
    );
    expect(screen.getByText('Показаны 1–10 из 25')).toBeInTheDocument();
    const select = screen.getByRole('combobox', { name: 'Записей на странице' });
    expect(select).toHaveValue('10');
    fireEvent.change(select, { target: { value: '20' } });
    expect(onPageSizeChange).toHaveBeenCalledWith(20);
    expect(screen.getByRole('button', { name: 'Страница 2' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Страница 3' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Предыдущая страница' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Следующая страница' })).toBeNull();
    expect(screen.queryByRole('button', { name: /Ввести номер страницы/ })).toBeNull();
    expect(screen.getByText('1').closest("[aria-current='page']")).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'Страница 2' }));
    expect(onChange).toHaveBeenCalledWith(2);
  });

  it('6+ у начала: края и стрелки вокруг текущей страницы', () => {
    renderWithProviders(
      <ListPagination
        page={4}
        totalPages={15}
        pageSize={10}
        onChange={vi.fn()}
        ariaLabel="Список товаров"
      />,
    );
    expect(screen.getByRole('button', { name: 'Страница 1' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Страница 15' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Предыдущая страница' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Следующая страница' })).toBeInTheDocument();
    expect(screen.getByText('4').closest("[aria-current='page']")).toBeTruthy();
    expect(screen.getByRole('button', { name: /Ввести номер страницы/ })).toBeInTheDocument();
  });

  it('6+ в середине: края 1 и T, стрелки вокруг центра', () => {
    const onChange = vi.fn();
    renderWithProviders(
      <ListPagination
        page={8}
        totalPages={15}
        pageSize={10}
        onChange={onChange}
        ariaLabel="Список товаров"
      />,
    );

    expect(screen.getByRole('button', { name: 'Страница 1' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Страница 15' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Предыдущая страница' }));
    expect(onChange).toHaveBeenCalledWith(7);

    fireEvent.click(screen.getByRole('button', { name: 'Следующая страница' }));
    expect(onChange).toHaveBeenCalledWith(9);

    fireEvent.click(screen.getByRole('button', { name: 'Страница 1' }));
    expect(onChange).toHaveBeenCalledWith(1);

    fireEvent.click(screen.getByRole('button', { name: 'Страница 15' }));
    expect(onChange).toHaveBeenCalledWith(15);
  });

  it('6+ на последней: кнопка вперёд отключена, предпоследняя кликабельна', () => {
    const onChange = vi.fn();
    renderWithProviders(
      <ListPagination
        page={15}
        totalPages={15}
        pageSize={10}
        onChange={onChange}
        ariaLabel="Список товаров"
      />,
    );

    expect(screen.getByRole('button', { name: 'Следующая страница' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Предыдущая страница' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Страница 14' })).toBeEnabled();
    expect(
      screen.getByRole('button', { name: 'Страница 15. Ввести номер страницы' }),
    ).toHaveAttribute('aria-current', 'page');

    fireEvent.click(screen.getByRole('button', { name: 'Страница 14' }));
    expect(onChange).toHaveBeenCalledWith(14);
  });

  it('в режиме disabled блокирует все кнопки', () => {
    const onChange = vi.fn();
    renderWithProviders(
      <ListPagination
        page={8}
        totalPages={15}
        pageSize={10}
        onChange={onChange}
        ariaLabel="Список товаров"
        disabled
      />,
    );

    for (const btn of screen.getAllByRole('button')) {
      expect(btn).toBeDisabled();
    }
    fireEvent.click(screen.getByRole('button', { name: 'Предыдущая страница' }));
    expect(onChange).not.toHaveBeenCalled();
  });

  describe('PageJump', () => {
    it('ограничивает длину ввода числом знаков totalPages', () => {
      const { input } = openPageJump(8, 15, 10);
      expect(input.maxLength).toBe(2);
      fireEvent.change(input, { target: { value: '999' } });
      expect(input.value).toBe('99');
    });

    it('не даёт вводить нецифровые символы и заменяет ведущий 0', () => {
      const { input } = openPageJump(8, 15, 10);
      fireEvent.change(input, { target: { value: '1a2' } });
      expect(input.value).toBe('12');
      fireEvent.change(input, { target: { value: '0' } });
      expect(input.value).toBe('0');
      fireEvent.change(input, { target: { value: '05' } });
      expect(input.value).toBe('5');
    });

    it('подтверждает ввод по Enter', () => {
      const { onChange, input } = openPageJump();
      fireEvent.change(input, { target: { value: '5' } });
      fireEvent.submit(input.closest('form')!);
      expect(onChange).toHaveBeenCalledTimes(1);
      expect(onChange).toHaveBeenCalledWith(5);
    });

    it('подтверждает ввод кликом по кнопке подтверждения', () => {
      const { onChange, input } = openPageJump();
      fireEvent.change(input, { target: { value: '4' } });
      fireEvent.click(screen.getByRole('button', { name: 'Подтвердить номер страницы' }));
      expect(onChange).toHaveBeenCalledTimes(1);
      expect(onChange).toHaveBeenCalledWith(4);
    });

    it('подтверждает ввод при потере фокуса (blur) с валидным номером', () => {
      const { onChange, input } = openPageJump();
      fireEvent.change(input, { target: { value: '3' } });
      fireEvent.blur(input);
      expect(onChange).toHaveBeenCalledTimes(1);
      expect(onChange).toHaveBeenCalledWith(3);
    });

    it('не вызывает onChange при отмене по Escape', () => {
      const { onChange, input } = openPageJump();
      fireEvent.change(input, { target: { value: '5' } });
      fireEvent.keyDown(input, { key: 'Escape' });
      fireEvent.blur(input);
      expect(onChange).not.toHaveBeenCalled();
    });

    it('не вызывает onChange при невалидном или пустом значении', () => {
      const { onChange, input } = openPageJump(8, 15, 10);
      const reportValidity = vi.spyOn(input, 'reportValidity').mockImplementation(() => false);

      fireEvent.change(input, { target: { value: '999' } });
      fireEvent.submit(input.closest('form')!);
      expect(reportValidity).toHaveBeenCalledTimes(1);
      expect(onChange).not.toHaveBeenCalled();

      fireEvent.change(input, { target: { value: '   ' } });
      fireEvent.blur(input);
      expect(onChange).not.toHaveBeenCalled();
    });
  });

  describe('сохранение положения скролла', () => {
    it('компенсирует сдвиг панели пагинации при переключении страниц', () => {
      const scrollBySpy = vi.spyOn(window, 'scrollBy').mockImplementation(() => {});
      let currentTop = 520;

      function Controlled() {
        const [page, setPage] = useState(1);
        return (
          <ListPagination
            page={page}
            totalPages={5}
            pageSize={5}
            totalItems={24}
            onChange={(nextPage) => {
              // На 5-й странице меньше карточек — панель уезжает вверх; при возврате — вниз.
              currentTop = nextPage === 5 ? 360 : 520;
              setPage(nextPage);
            }}
            ariaLabel="Список товаров"
          />
        );
      }

      const { container } = renderWithProviders(<Controlled />);
      const nav = container.querySelector('nav')!;
      vi.spyOn(nav, 'getBoundingClientRect').mockImplementation(
        () => ({ top: currentTop }) as DOMRect,
      );

      fireEvent.click(screen.getByRole('button', { name: 'Страница 5' }));
      expect(scrollBySpy).toHaveBeenCalledWith({ top: -160, behavior: 'instant' });

      scrollBySpy.mockClear();
      fireEvent.click(screen.getByRole('button', { name: 'Страница 4' }));
      expect(scrollBySpy).toHaveBeenCalledWith({ top: 160, behavior: 'instant' });

      scrollBySpy.mockRestore();
    });

    it('компенсирует сдвиг панели пагинации при смене размера страницы', () => {
      const scrollBySpy = vi.spyOn(window, 'scrollBy').mockImplementation(() => {});
      let currentTop = 500;

      function Controlled() {
        const [page, setPage] = useState(1);
        const [pageSize, setPageSize] = useState(5);
        return (
          <ListPagination
            page={page}
            totalPages={Math.ceil(24 / pageSize)}
            pageSize={pageSize}
            totalItems={24}
            onChange={setPage}
            onPageSizeChange={(nextSize) => {
              currentTop = nextSize === 10 ? 820 : 500;
              setPageSize(nextSize);
              setPage(1);
            }}
            ariaLabel="Список товаров"
          />
        );
      }

      const { container } = renderWithProviders(<Controlled />);
      const nav = container.querySelector('nav')!;
      vi.spyOn(nav, 'getBoundingClientRect').mockImplementation(
        () => ({ top: currentTop }) as DOMRect,
      );

      const select = screen.getByRole('combobox', { name: 'Записей на странице' });
      expect(screen.getByRole('option', { name: '100' })).toBeInTheDocument();
      select.focus();
      expect(select).toHaveFocus();
      fireEvent.change(select, { target: { value: '10' } });
      expect(select).not.toHaveFocus();
      expect(scrollBySpy).toHaveBeenCalledWith({ top: 320, behavior: 'instant' });

      scrollBySpy.mockRestore();
    });
  });
});
