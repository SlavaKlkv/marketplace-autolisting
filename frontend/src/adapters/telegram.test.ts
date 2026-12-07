import { afterEach, describe, expect, it, vi } from 'vitest';

import { getTelegramContext } from './telegram';

describe('getTelegramContext', () => {
  afterEach(() => {
    Reflect.deleteProperty(window, 'Telegram');
  });

  it('возвращает пустой контекст вне Telegram', () => {
    expect(getTelegramContext()).toEqual({
      isTelegramEnvironment: false,
      initData: '',
      languageCode: null,
    });
  });

  it('читает WebApp и вызывает ready()', () => {
    const ready = vi.fn();
    Object.defineProperty(window, 'Telegram', {
      configurable: true,
      value: {
        WebApp: {
          initData: 'query=1',
          initDataUnsafe: { user: { language_code: 'en' } },
          ready,
        },
      },
    });

    expect(getTelegramContext()).toEqual({
      isTelegramEnvironment: true,
      initData: 'query=1',
      languageCode: 'en',
    });
    expect(ready).toHaveBeenCalledOnce();
  });
});
