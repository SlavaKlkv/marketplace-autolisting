import { afterEach, describe, expect, it, vi } from 'vitest';

import { getTelegramContext } from './telegram';

describe('getTelegramContext', () => {
  afterEach(() => {
    Reflect.deleteProperty(window, 'Telegram');
    document.documentElement.removeAttribute('data-tg-webapp');
    document.documentElement.removeAttribute('data-tg-fullscreen');
    document.documentElement.style.removeProperty('--tg-safe-area-inset-top');
    document.documentElement.style.removeProperty('--tg-content-safe-area-inset-top');
  });

  it('возвращает пустой контекст вне Telegram', () => {
    expect(getTelegramContext()).toEqual({
      isTelegramEnvironment: false,
      initData: '',
      languageCode: null,
    });
  });

  it('в обычном браузере со SDK не считается Telegram-окружением при пустом initData', () => {
    const ready = vi.fn();
    Object.defineProperty(window, 'Telegram', {
      configurable: true,
      value: {
        WebApp: {
          initData: '',
          initDataUnsafe: {},
          ready,
          expand: vi.fn(),
        },
      },
    });

    expect(getTelegramContext()).toEqual({
      isTelegramEnvironment: false,
      initData: '',
      languageCode: null,
    });
    expect(ready).not.toHaveBeenCalled();
    expect(document.documentElement.getAttribute('data-tg-webapp')).toBeNull();
  });

  it('читает WebApp, разворачивает, запрашивает fullscreen и применяет safe area', () => {
    const ready = vi.fn();
    const expand = vi.fn();
    const requestFullscreen = vi.fn();
    const onEvent = vi.fn();
    Object.defineProperty(window, 'Telegram', {
      configurable: true,
      value: {
        WebApp: {
          initData: 'query=1',
          initDataUnsafe: { user: { language_code: 'en' } },
          isFullscreen: false,
          safeAreaInset: { top: 44, bottom: 34 },
          contentSafeAreaInset: { top: 46, bottom: 0 },
          ready,
          expand,
          requestFullscreen,
          isVersionAtLeast: vi.fn(() => true),
          onEvent,
        },
      },
    });

    expect(getTelegramContext()).toEqual({
      isTelegramEnvironment: true,
      initData: 'query=1',
      languageCode: 'en',
    });
    expect(ready).toHaveBeenCalledOnce();
    // Без platform клиент считается мобильным: авторазворот (expand + fullscreen).
    expect(expand).toHaveBeenCalledOnce();
    expect(requestFullscreen).toHaveBeenCalledOnce();
    expect(onEvent).toHaveBeenCalledTimes(3);
    expect(document.documentElement.getAttribute('data-tg-webapp')).toBe('true');
    expect(document.documentElement.style.getPropertyValue('--tg-safe-area-inset-top')).toBe(
      '44px',
    );
    expect(
      document.documentElement.style.getPropertyValue('--tg-content-safe-area-inset-top'),
    ).toBe('46px');
  });

  it('не запрашивает fullscreen повторно, если Mini App уже в полноэкранном режиме', () => {
    const ready = vi.fn();
    const expand = vi.fn();
    const requestFullscreen = vi.fn();
    Object.defineProperty(window, 'Telegram', {
      configurable: true,
      value: {
        WebApp: {
          initData: 'query=2',
          isFullscreen: true,
          ready,
          expand,
          requestFullscreen,
        },
      },
    });

    expect(getTelegramContext()).toEqual({
      isTelegramEnvironment: true,
      initData: 'query=2',
      languageCode: null,
    });
    expect(ready).toHaveBeenCalledOnce();
    expect(expand).toHaveBeenCalledOnce();
    expect(requestFullscreen).not.toHaveBeenCalled();
    expect(document.documentElement.getAttribute('data-tg-fullscreen')).toBe('true');
  });

  it.each(['tdesktop', 'macos', 'weba', 'webb', 'webk', 'webt'])(
    'на десктопной платформе %s не разворачивается (разворот только на телефоне)',
    (platform) => {
      const requestFullscreen = vi.fn();
      const ready = vi.fn();
      const expand = vi.fn();
      Object.defineProperty(window, 'Telegram', {
        configurable: true,
        value: {
          WebApp: {
            initData: 'query=4',
            isFullscreen: false,
            platform,
            ready,
            expand,
            requestFullscreen,
            isVersionAtLeast: vi.fn(() => true),
            onEvent: vi.fn(),
          },
        },
      });

      expect(getTelegramContext()).toEqual({
        isTelegramEnvironment: true,
        initData: 'query=4',
        languageCode: null,
      });
      expect(ready).toHaveBeenCalledOnce();
      // На десктопе (включая Telegram Web) expand() и fullscreen не вызываем: иначе
      // модалка растягивается на всё окно браузера.
      expect(expand).not.toHaveBeenCalled();
      expect(requestFullscreen).not.toHaveBeenCalled();
      expect(document.documentElement.getAttribute('data-tg-fullscreen')).toBeNull();
    },
  );

  it.each(['ios', 'android'])(
    'на мобильном Telegram (%s) разворачивается и запрашивает fullscreen',
    (platform) => {
      const ready = vi.fn();
      const expand = vi.fn();
      const requestFullscreen = vi.fn();
      Object.defineProperty(window, 'Telegram', {
        configurable: true,
        value: {
          WebApp: {
            initData: 'query=5',
            isFullscreen: false,
            platform,
            ready,
            expand,
            requestFullscreen,
            isVersionAtLeast: vi.fn(() => true),
            onEvent: vi.fn(),
          },
        },
      });

      expect(getTelegramContext().isTelegramEnvironment).toBe(true);
      expect(ready).toHaveBeenCalledOnce();
      expect(expand).toHaveBeenCalledOnce();
      expect(requestFullscreen).toHaveBeenCalledOnce();
    },
  );

  it('на мобильном Telegram не вызывает requestFullscreen, если версия SDK ниже 8.0', () => {
    const expand = vi.fn();
    const requestFullscreen = vi.fn();
    Object.defineProperty(window, 'Telegram', {
      configurable: true,
      value: {
        WebApp: {
          initData: 'query=9',
          isFullscreen: false,
          platform: 'android',
          ready: vi.fn(),
          expand,
          requestFullscreen,
          isVersionAtLeast: vi.fn((version: string) => version !== '8.0'),
          onEvent: vi.fn(),
        },
      },
    });

    expect(getTelegramContext().isTelegramEnvironment).toBe(true);
    expect(expand).toHaveBeenCalledOnce();
    expect(requestFullscreen).not.toHaveBeenCalled();
  });

  it.each(['tdesktop', 'macos', 'weba', 'webb', 'webk', 'webt'])(
    'на десктопной платформе %s не разворачивается во fullscreen, если клиент Telegram открыл его сам',
    (platform) => {
      const exitFullscreen = vi.fn();
      const requestFullscreen = vi.fn();
      Object.defineProperty(window, 'Telegram', {
        configurable: true,
        value: {
          WebApp: {
            initData: 'query=6',
            isFullscreen: true,
            platform,
            ready: vi.fn(),
            expand: vi.fn(),
            exitFullscreen,
            isVersionAtLeast: vi.fn(() => true),
            onEvent: vi.fn(),
          },
        },
      });

      expect(getTelegramContext().isTelegramEnvironment).toBe(true);
      expect(exitFullscreen).toHaveBeenCalledOnce();
      expect(requestFullscreen).not.toHaveBeenCalled();
      // На десктопе окно всегда обычное — data-tg-fullscreen не ставим.
      expect(document.documentElement.getAttribute('data-tg-fullscreen')).toBeNull();
    },
  );

  it('на мобильной платформе в уже открытом fullscreen не выходит из него', () => {
    const exitFullscreen = vi.fn();
    const requestFullscreen = vi.fn();
    Object.defineProperty(window, 'Telegram', {
      configurable: true,
      value: {
        WebApp: {
          initData: 'query=7',
          isFullscreen: true,
          platform: 'ios',
          ready: vi.fn(),
          expand: vi.fn(),
          requestFullscreen,
          exitFullscreen,
          isVersionAtLeast: vi.fn(() => true),
          onEvent: vi.fn(),
        },
      },
    });

    expect(getTelegramContext().isTelegramEnvironment).toBe(true);
    expect(exitFullscreen).not.toHaveBeenCalled();
    expect(requestFullscreen).not.toHaveBeenCalled();
  });

  it('не падает на клиентах без expand()/requestFullscreen() и с пустым платформенным значением', () => {
    const ready = vi.fn();
    Object.defineProperty(window, 'Telegram', {
      configurable: true,
      value: {
        WebApp: {
          initData: 'query=3',
          isFullscreen: false,
          ready,
        },
      },
    });

    expect(getTelegramContext()).toEqual({
      isTelegramEnvironment: true,
      initData: 'query=3',
      languageCode: null,
    });
    expect(ready).toHaveBeenCalledOnce();
    expect(document.documentElement.getAttribute('data-tg-fullscreen')).toBeNull();
  });
});
