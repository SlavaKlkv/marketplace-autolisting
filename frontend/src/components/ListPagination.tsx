import { useLayoutEffect, useRef, useState } from 'react';
import { Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { buildPaginationItems, sanitizePaginationPageInput } from '../utils/pagination';
import '../styles/pagination.css';

const DEFAULT_PAGE_SIZE_OPTIONS = [5, 10, 20, 50, 100] as const;

interface ListPaginationProps {
  page: number;
  totalPages: number;
  pageSize: number;
  totalItems?: number;
  pageSizeOptions?: readonly number[];
  onChange: (page: number) => void;
  onPageSizeChange?: (pageSize: number) => void;
  ariaLabel: string;
  size?: 'xs' | 'sm' | 'md' | 'lg' | 'xl';
  disabled?: boolean;
}

/** Панель пагинации списков (<= 5 слотов, сводка элементов, выбор количества на странице и быстрый ввод номера). */
export function ListPagination({
  page,
  totalPages,
  pageSize,
  totalItems,
  pageSizeOptions = DEFAULT_PAGE_SIZE_OPTIONS,
  onChange,
  onPageSizeChange,
  ariaLabel,
  size = 'xs',
  disabled = false,
}: ListPaginationProps) {
  const { t } = useTranslation();
  const navRef = useRef<HTMLElement>(null);
  const anchorTopRef = useRef<number | null>(null);

  const captureScrollAnchor = () => {
    const nav = navRef.current;
    if (!nav) return;
    anchorTopRef.current = nav.getBoundingClientRect().top;
  };

  useLayoutEffect(() => {
    const anchorTop = anchorTopRef.current;
    if (anchorTop === null) return;
    anchorTopRef.current = null;
    const nav = navRef.current;
    if (!nav) return;
    const delta = nav.getBoundingClientRect().top - anchorTop;
    if (Math.abs(delta) > 0.5) {
      window.scrollBy?.({ top: delta, behavior: 'instant' });
    }
  }, [page, pageSize]);

  const normalizedOptions = Array.from(new Set([...pageSizeOptions, pageSize])).sort(
    (a, b) => a - b,
  );
  const minOption = normalizedOptions[0] ?? pageSize;

  if (totalItems !== undefined) {
    if (totalItems <= 0) {
      return null;
    }
    if (totalPages <= 1 && (!onPageSizeChange || totalItems <= minOption)) {
      return null;
    }
  } else if (totalPages <= 1) {
    return null;
  }

  const safeTotalPages = Math.max(1, totalPages);
  const safePage = Math.min(Math.max(1, page), safeTotalPages);
  const items = buildPaginationItems(safePage, safeTotalPages);
  // Ввод номера только в стрелочном режиме; когда все цифры в ряд — только подсветка.
  const jumpEditable = items.some((item) => item.type === 'prev' || item.type === 'next');

  const hasSummary = totalItems !== undefined && totalItems > 0;
  const from = hasSummary ? (safePage - 1) * pageSize + 1 : 0;
  const to = hasSummary ? Math.min(totalItems, safePage * pageSize) : 0;

  const goToPage = (nextPage: number) => {
    if (disabled || nextPage < 1 || nextPage > safeTotalPages || nextPage === safePage) {
      return;
    }
    captureScrollAnchor();
    onChange(nextPage);
  };

  return (
    <nav ref={navRef} className="mp-pagination" data-size={size} aria-label={ariaLabel}>
      <div className="mp-pagination-meta">
        <Text size="xs" c="dimmed">
          {hasSummary
            ? t('paginationSummary', { from, to, total: totalItems })
            : t('cardsPaginationLabel', { page: safePage, total: safeTotalPages })}
        </Text>
        {onPageSizeChange ? (
          <label className="mp-pagination-per-page">
            <span>{t('paginationPerPageLabel')}</span>
            <select
              aria-label={t('paginationPerPageAriaLabel')}
              value={pageSize}
              disabled={disabled}
              onChange={(event) => {
                const next = Number(event.target.value);
                event.currentTarget.blur();
                if (next === pageSize || !normalizedOptions.includes(next)) {
                  return;
                }
                captureScrollAnchor();
                onPageSizeChange(next);
              }}
            >
              {normalizedOptions.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <Text size="xs" c="dimmed" ta="right">
            {t('cardsPerPageLabel', { perPage: pageSize })}
          </Text>
        )}
      </div>
      {safeTotalPages > 1 ? (
        <div className="mp-pagination-controls">
          <div className="mp-pagination-pages">
            {items.map((item, index) => {
              if (item.type === 'current') {
                return (
                  <PageJump
                    key={`current-${index}`}
                    page={item.page}
                    totalPages={safeTotalPages}
                    disabled={disabled}
                    onPageChange={goToPage}
                    current
                    editable={jumpEditable}
                  />
                );
              }
              if (item.type === 'prev' || item.type === 'next') {
                const atEdge = item.type === 'prev' ? safePage <= 1 : safePage >= safeTotalPages;
                return (
                  <button
                    key={`${item.type}-${index}`}
                    type="button"
                    className="mp-pagination-page"
                    disabled={disabled || atEdge}
                    aria-label={
                      item.type === 'prev' ? t('paginationPrevPage') : t('paginationNextPage')
                    }
                    onClick={() => goToPage(item.page)}
                  >
                    <PaginationChevron direction={item.type === 'prev' ? 'prev' : 'next'} />
                  </button>
                );
              }
              return (
                <button
                  key={`${item.type}-${item.page}-${index}`}
                  type="button"
                  className="mp-pagination-page"
                  disabled={disabled || item.page === safePage}
                  aria-label={t('paginationPageNumber', { page: item.page })}
                  onClick={() => goToPage(item.page)}
                >
                  {item.page}
                </button>
              );
            })}
          </div>
        </div>
      ) : null}
    </nav>
  );
}

function PaginationChevron({ direction }: { direction: 'prev' | 'next' }) {
  return (
    <svg className="mp-pagination-chevron" viewBox="0 0 8 12" aria-hidden="true">
      <path d={direction === 'prev' ? 'M6.5 1 1.5 6l5 5' : 'M1.5 1 6.5 6l-5 5'} />
    </svg>
  );
}

function PageJump({
  page,
  totalPages,
  disabled,
  onPageChange,
  current = false,
  editable = true,
}: {
  page: number;
  totalPages: number;
  disabled: boolean;
  onPageChange: (page: number) => void;
  current?: boolean;
  editable?: boolean;
}) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const formRef = useRef<HTMLFormElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const cancelledRef = useRef(false);
  const committedRef = useRef(false);
  const maxDigits = String(Math.max(1, totalPages)).length;

  const close = (restoreFocus = true) => {
    setEditing(false);
    if (restoreFocus) {
      requestAnimationFrame(() => triggerRef.current?.focus({ preventScroll: true }));
    }
  };

  const startEditing = () => {
    cancelledRef.current = false;
    committedRef.current = false;
    setEditing(true);
  };

  const commitValue = (
    input: HTMLInputElement,
    { reportInvalid }: { reportInvalid: boolean },
  ): boolean => {
    if (committedRef.current) return true;
    const value = sanitizePaginationPageInput(input.value.trim(), maxDigits);
    const next = Number(value);
    if (
      value === '' ||
      !/^\d+$/.test(value) ||
      !Number.isSafeInteger(next) ||
      next < 1 ||
      next > totalPages
    ) {
      if (reportInvalid) {
        input.setCustomValidity(t('paginationJumpInvalid', { total: totalPages }));
        input.reportValidity();
      }
      return false;
    }
    committedRef.current = true;
    onPageChange(next);
    return true;
  };

  if (editing && !disabled) {
    return (
      <form
        ref={formRef}
        className="mp-pagination-jump-form"
        onSubmit={(event) => {
          event.preventDefault();
          const input = inputRef.current;
          if (!input) return;
          if (commitValue(input, { reportInvalid: true })) {
            close();
          }
        }}
      >
        <input
          ref={inputRef}
          className="mp-pagination-page mp-pagination-page-input"
          type="text"
          inputMode="numeric"
          enterKeyHint="go"
          pattern="[0-9]*"
          maxLength={maxDigits}
          aria-label={t('paginationJumpInputAriaLabel', { total: totalPages })}
          title={t('paginationJumpInputTitle', { total: totalPages })}
          defaultValue={current || editable ? String(page) : ''}
          placeholder="№"
          autoFocus
          style={{ width: `${Math.max(3, maxDigits + 2)}ch` }}
          onFocus={(event) => event.currentTarget.select()}
          onChange={(event) => {
            const input = event.currentTarget;
            input.setCustomValidity('');
            const next = sanitizePaginationPageInput(input.value, maxDigits);
            if (input.value !== next) {
              input.value = next;
            }
          }}
          onBeforeInput={(event) => {
            const native = event.nativeEvent as InputEvent;
            const data = native.data;
            if (data == null || data === '') return;
            if (/\D/.test(data)) {
              event.preventDefault();
              return;
            }
            const input = event.currentTarget;
            if (
              input.value === '0' &&
              input.selectionStart === input.selectionEnd &&
              (input.selectionStart ?? 0) >= 1
            ) {
              event.preventDefault();
              input.value = sanitizePaginationPageInput(data, maxDigits);
              input.setSelectionRange(input.value.length, input.value.length);
              input.setCustomValidity('');
            }
          }}
          onBlur={(event) => {
            if (formRef.current?.contains(event.relatedTarget as Node)) {
              return;
            }
            if (!cancelledRef.current) {
              commitValue(event.currentTarget, { reportInvalid: false });
            }
            close(false);
          }}
          onKeyDown={(event) => {
            if (event.key === 'Escape') {
              event.preventDefault();
              cancelledRef.current = true;
              close();
            }
          }}
        />
        <button
          type="submit"
          className="mp-pagination-jump-submit"
          aria-label={t('paginationJumpSubmitAriaLabel')}
          title={t('paginationJumpSubmitTitle')}
          onMouseDown={(event) => event.preventDefault()}
        >
          <svg className="mp-pagination-jump-check" viewBox="0 0 12 10" aria-hidden="true">
            <path d="M1.5 5.2 4.6 8.3 10.5 1.5" />
          </svg>
        </button>
      </form>
    );
  }

  if (current && (!editable || totalPages === 1)) {
    return (
      <span className="mp-pagination-page active" aria-current="page">
        {page}
      </span>
    );
  }

  return (
    <button
      ref={triggerRef}
      type="button"
      className={
        current
          ? 'mp-pagination-page active mp-pagination-page-editable'
          : editable
            ? 'mp-pagination-page mp-pagination-page-editable'
            : 'mp-pagination-ellipsis mp-pagination-jump-trigger'
      }
      aria-current={current ? 'page' : undefined}
      aria-label={
        current || editable ? t('paginationJumpAriaLabel', { page }) : t('paginationJumpTitle')
      }
      title={t('paginationJumpTitle')}
      disabled={disabled}
      onClick={startEditing}
    >
      {current || editable ? page : '…'}
    </button>
  );
}
