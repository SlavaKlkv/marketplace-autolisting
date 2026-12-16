import type { WheelEvent } from 'react';

/**
 * Куда колесо мыши должно прокрутить событие внутри контейнера.
 *
 * Сначала ищем ближайший внутренний скролл-контейнер под курсором (например,
 * список версий) — пока он может двигаться в сторону прокрутки, колесо
 * остаётся у него. Затем пробуем сам контейнер. Если двигаться больше некуда —
 * возвращаем null: колесо отдаётся странице.
 */
function findScrollOwner(
  container: HTMLElement,
  target: HTMLElement | null,
  delta: number,
): HTMLElement | null {
  let inner = target;
  while (inner && inner !== container) {
    if (inner.scrollHeight > inner.clientHeight + 1) {
      const overflowY = getComputedStyle(inner).overflowY;
      if (overflowY === 'auto' || overflowY === 'scroll') {
        const atTop = inner.scrollTop <= 0;
        const atBottom = inner.scrollTop + inner.clientHeight >= inner.scrollHeight - 1;
        if ((delta < 0 && !atTop) || (delta > 0 && !atBottom)) {
          return inner;
        }
      }
    }
    inner = inner.parentElement;
  }

  const canScroll = container.scrollHeight > container.clientHeight + 1;
  const atTop = container.scrollTop <= 0;
  const atBottom = container.scrollTop + container.clientHeight >= container.scrollHeight - 1;
  const containerCanMove = canScroll && ((delta < 0 && !atTop) || (delta > 0 && !atBottom));
  return containerCanMove ? container : null;
}

/**
 * Скролл-цепочка для собственного скролл-контейнера: пока он (или вложенный
 * скролл под курсором) может двигаться — прокручиваем его, а у конца отдаём
 * колесо странице. Нужна, потому что нативный overscroll-behavior на
 * sticky-панели не всегда доносит колесо до страницы, а левая колонка должна
 * оставаться неподвижной, пока курсор над правой.
 */
export function handleScrollChainWheel(event: WheelEvent<HTMLElement>) {
  const container = event.currentTarget;
  // Изменение масштаба (Ctrl/Cmd + колесо) не трогаем.
  if (event.ctrlKey || event.metaKey) {
    return;
  }
  // Горизонтальный свайп/наклон колеса оставляем браузеру.
  if (Math.abs(event.deltaX) > Math.abs(event.deltaY)) {
    return;
  }
  const delta = event.deltaY;
  if (delta === 0) {
    return;
  }

  const target = event.target as HTMLElement | null;
  if (findScrollOwner(container, target, delta)) {
    return;
  }

  // Контейнер дальше не двигается — колесо отдаём странице. preventDefault
  // нужен, чтобы браузер не «докрутил» заодно и что-то горизонтальное.
  event.preventDefault();
  // В режиме строк deltaY — число строк, а не пикселей.
  const pixels = event.deltaMode === 1 ? delta * 32 : delta;
  window.scrollBy?.(0, pixels);
}
