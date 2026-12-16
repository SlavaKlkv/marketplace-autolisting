/** Изолированный адаптер Telegram Mini App, отделяющий UI от Telegram WebApp SDK. */

interface TelegramSafeAreaInset {
  top?: number;
  bottom?: number;
  left?: number;
  right?: number;
}

interface TelegramWebApp {
  initData?: string;
  initDataUnsafe?: {
    user?: {
      language_code?: string;
    };
  };
  isFullscreen?: boolean;
  safeAreaInset?: TelegramSafeAreaInset;
  contentSafeAreaInset?: TelegramSafeAreaInset;
  ready?: () => void;
  expand?: () => void;
  requestFullscreen?: () => void;
  isVersionAtLeast?: (version: string) => boolean;
  onEvent?: (eventType: string, eventHandler: () => void) => void;
}

interface TelegramWebAppContext {
  isTelegramEnvironment: boolean;
  initData: string;
  languageCode: string | null;
}

interface TelegramWindow extends Window {
  Telegram?: {
    WebApp?: TelegramWebApp;
  };
}

let boundWebApp: TelegramWebApp | null = null;

function applySafeAreaCssVars(webApp: TelegramWebApp): void {
  const root = document.documentElement;
  root.setAttribute('data-tg-webapp', 'true');
  if (webApp.isFullscreen) {
    root.setAttribute('data-tg-fullscreen', 'true');
  } else {
    root.removeAttribute('data-tg-fullscreen');
  }

  const safe = webApp.safeAreaInset;
  if (safe) {
    if (typeof safe.top === 'number') {
      root.style.setProperty('--tg-safe-area-inset-top', `${safe.top}px`);
    }
    if (typeof safe.bottom === 'number') {
      root.style.setProperty('--tg-safe-area-inset-bottom', `${safe.bottom}px`);
    }
    if (typeof safe.left === 'number') {
      root.style.setProperty('--tg-safe-area-inset-left', `${safe.left}px`);
    }
    if (typeof safe.right === 'number') {
      root.style.setProperty('--tg-safe-area-inset-right', `${safe.right}px`);
    }
  }

  const contentSafe = webApp.contentSafeAreaInset;
  if (contentSafe) {
    if (typeof contentSafe.top === 'number') {
      root.style.setProperty('--tg-content-safe-area-inset-top', `${contentSafe.top}px`);
    }
    if (typeof contentSafe.bottom === 'number') {
      root.style.setProperty('--tg-content-safe-area-inset-bottom', `${contentSafe.bottom}px`);
    }
    if (typeof contentSafe.left === 'number') {
      root.style.setProperty('--tg-content-safe-area-inset-left', `${contentSafe.left}px`);
    }
    if (typeof contentSafe.right === 'number') {
      root.style.setProperty('--tg-content-safe-area-inset-right', `${contentSafe.right}px`);
    }
  }
}

/**
 * Читает минимальный контекст Telegram WebApp и разворачивает Mini App на весь экран.
 * Fullscreen (Bot API 8.0+) убирает нативную шапку Telegram: сверху остаются только
 * плавающие кнопки «Закрыть/⌄/⋯», поэтому контент сдвигается вниз через
 * safeAreaInset + contentSafeAreaInset (атрибут data-tg-fullscreen).
 */
export function getTelegramContext(): TelegramWebAppContext {
  const tgWindow = window as TelegramWindow;
  const webApp = tgWindow.Telegram?.WebApp;
  if (!webApp) {
    return {
      isTelegramEnvironment: false,
      initData: '',
      languageCode: null,
    };
  }

  // SDK telegram-web-app.js загружается и в обычном браузере: объект WebApp есть всегда,
  // а настоящий Telegram распознаётся по непустому initData.
  if (!webApp.initData) {
    return {
      isTelegramEnvironment: false,
      initData: '',
      languageCode: null,
    };
  }

  webApp.ready?.();
  webApp.expand?.();

  // Запрашиваем fullscreen только на клиентах, где метод есть (Bot API 8.0+),
  // и не раньше следующего кадра: insets приходят уже без нативной шапки.
  if (
    !webApp.isFullscreen &&
    typeof webApp.requestFullscreen === 'function' &&
    (typeof webApp.isVersionAtLeast !== 'function' || webApp.isVersionAtLeast('8.0'))
  ) {
    try {
      webApp.requestFullscreen();
    } catch {
      // Игнорируем отказ на клиентах, где полноэкранный режим не поддерживается.
    }
  }

  applySafeAreaCssVars(webApp);
  if (boundWebApp !== webApp) {
    boundWebApp = webApp;
    const syncInsets = () => applySafeAreaCssVars(webApp);
    webApp.onEvent?.('safeAreaChanged', syncInsets);
    webApp.onEvent?.('contentSafeAreaChanged', syncInsets);
    webApp.onEvent?.('fullscreenChanged', syncInsets);
  }

  return {
    isTelegramEnvironment: true,
    initData: webApp.initData ?? '',
    languageCode: webApp.initDataUnsafe?.user?.language_code ?? null,
  };
}
