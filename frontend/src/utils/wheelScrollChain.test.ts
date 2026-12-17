import { describe, expect, it, vi } from 'vitest';
import type { WheelEvent } from 'react';

import { handleScrollChainWheel } from './wheelScrollChain';

function makeElement(options: {
  scrollHeight: number;
  clientHeight: number;
  scrollTop?: number;
  overflowY?: string;
}): HTMLElement {
  const el = document.createElement('div');
  el.style.overflowY = options.overflowY ?? 'auto';
  Object.defineProperty(el, 'scrollHeight', { value: options.scrollHeight, configurable: true });
  Object.defineProperty(el, 'clientHeight', { value: options.clientHeight, configurable: true });
  el.scrollTop = options.scrollTop ?? 0;
  return el;
}

function makeWheel(
  target: HTMLElement,
  currentTarget: HTMLElement,
  deltaY: number,
  overrides: Partial<WheelEvent<HTMLElement>> = {},
) {
  const preventDefault = vi.fn();
  const event = {
    currentTarget,
    target,
    deltaY,
    deltaX: 0,
    deltaMode: 0,
    ctrlKey: false,
    metaKey: false,
    preventDefault,
    ...overrides,
  } as unknown as WheelEvent<HTMLElement>;
  return { event, preventDefault };
}

describe('handleScrollChainWheel', () => {
  it('не вмешивается, пока контейнер может скроллиться в сторону прокрутки', () => {
    const panel = makeElement({ scrollHeight: 1000, clientHeight: 500, scrollTop: 100 });
    document.body.appendChild(panel);
    const scrollBy = vi.spyOn(window, 'scrollBy').mockImplementation(() => {});
    const { event, preventDefault } = makeWheel(panel, panel, 120);

    handleScrollChainWheel(event);

    expect(preventDefault).not.toHaveBeenCalled();
    expect(scrollBy).not.toHaveBeenCalled();
    scrollBy.mockRestore();
  });

  it('отдаёт колесо странице, когда контейнер уже у конца', () => {
    const panel = makeElement({ scrollHeight: 1000, clientHeight: 500, scrollTop: 500 });
    document.body.appendChild(panel);
    const scrollBy = vi.spyOn(window, 'scrollBy').mockImplementation(() => {});
    const { event, preventDefault } = makeWheel(panel, panel, 120);

    handleScrollChainWheel(event);

    expect(preventDefault).toHaveBeenCalledTimes(1);
    expect(scrollBy).toHaveBeenCalledWith(0, 120);
    scrollBy.mockRestore();
  });

  it('даёт вложенному скролл-контейнеру прокрутиться раньше внешнего', () => {
    const panel = makeElement({ scrollHeight: 1000, clientHeight: 500, scrollTop: 0 });
    const inner = makeElement({
      scrollHeight: 600,
      clientHeight: 200,
      scrollTop: 100,
      overflowY: 'auto',
    });
    panel.appendChild(inner);
    document.body.appendChild(panel);
    const scrollBy = vi.spyOn(window, 'scrollBy').mockImplementation(() => {});
    const { event, preventDefault } = makeWheel(inner, panel, 120);

    handleScrollChainWheel(event);

    expect(preventDefault).not.toHaveBeenCalled();
    expect(scrollBy).not.toHaveBeenCalled();
    scrollBy.mockRestore();
  });

  it('переводит строчный deltaMode в пиксели для страницы', () => {
    const panel = makeElement({ scrollHeight: 400, clientHeight: 500, scrollTop: 0 });
    document.body.appendChild(panel);
    const scrollBy = vi.spyOn(window, 'scrollBy').mockImplementation(() => {});
    const { event } = makeWheel(panel, panel, 3, { deltaMode: 1 });

    handleScrollChainWheel(event);

    expect(scrollBy).toHaveBeenCalledWith(0, 96);
    scrollBy.mockRestore();
  });

  it('не трогает горизонтальный свайп и масштабирование', () => {
    const panel = makeElement({ scrollHeight: 400, clientHeight: 500, scrollTop: 0 });
    document.body.appendChild(panel);
    const scrollBy = vi.spyOn(window, 'scrollBy').mockImplementation(() => {});

    const horizontal = makeWheel(panel, panel, 10, { deltaX: 50 });
    handleScrollChainWheel(horizontal.event);
    const zoom = makeWheel(panel, panel, 10, { ctrlKey: true });
    handleScrollChainWheel(zoom.event);

    expect(horizontal.preventDefault).not.toHaveBeenCalled();
    expect(zoom.preventDefault).not.toHaveBeenCalled();
    expect(scrollBy).not.toHaveBeenCalled();
    scrollBy.mockRestore();
  });
});
