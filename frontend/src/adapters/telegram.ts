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
  platform?: string;
  safeAreaInset?: TelegramSafeAreaInset;
  contentSafeAreaInset?: TelegramSafeAreaInset;
  ready?: () => void;
  expand?: () => void;
  exitFullscreen?: () => void;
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
let exitingDesktopFullscreen = false;

/**
 * Десктопные клиенты Telegram (Desktop/Web): если клиент сам открыл Mini App во fullscreen,
 * выходим из него, чтобы окно оставалось обычным. Авторазворот при этом выключен везде.
 * Значения platform см. в Telegram Web App SDK: tdesktop, macos, weba, webb, webk, webt.
 */
function isDesktopTelegramPlatform(platform: string | undefined): boolean {
  if (!platform) {
    return false;
  }
  const value = platform.toLowerCase();
  return (
    value === 'tdesktop' ||
    value === 'macos' ||
    value === 'weba' ||
    value === 'webb' ||
    value === 'webk' ||
    value === 'webt'
  );
}

function applySafeAreaCssVars(webApp: TelegramWebApp): void {
  const root = document.documentElement;
  root.setAttribute('data-tg-webapp', 'true');
  // На десктопе fullscreen не поддерживаем: даже если клиент открыл Mini App
  // во fullscreen (BotFather → Fullscreen), layout остаётся обычным окном.
  const isFullscreenActive =
    webApp.isFullscreen === true &&
    !isDesktopTelegramPlatform(webApp.platform) &&
    !exitingDesktopFullscreen;
  if (isFullscreenActive) {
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
 * Читает минимальный контекст Telegram WebApp. Авторазворот выключен везде (как в боте):
 * expand() и requestFullscreen() не вызываются ни на мобильных, ни на десктопных
 * клиентах — Mini App остаётся в обычном окне, размер которого задаёт клиент Telegram.
 * Если клиент сам открыл Mini App во fullscreen (BotFather → Fullscreen), на десктопе
 * (Desktop/Web) явно выходим из него и не ставим data-tg-fullscreen; на мобильном
 * fullscreen-инсеты остаются, чтобы контент не уходил под плавающие кнопки «Закрыть/⌄/⋯».
 */
/**
 * Открыта ли SPA в клиенте Telegram (Mini App). В обычном браузере (в т.ч. со
 * загруженным telegram-web-app.js без initData) возвращает false — это основа для
 * «веб vs бот» текстов интерфейса.
 */
export function isTelegramEnvironment(): boolean {
  return getTelegramContext().isTelegramEnvironment;
}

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

  const isNewWebApp = boundWebApp !== webApp;
  const isDesktop = isDesktopTelegramPlatform(webApp.platform);

  webApp.ready?.();

  // Авторазворот выключен везде, как в боте: ни expand(), ни requestFullscreen() не
  // вызываем — Mini App остаётся в обычном окне, размер которого задаёт клиент Telegram
  // (Launch Mode в BotFather), а не приложение. Если клиент сам открыл fullscreen
  // (tgWebAppFullscreen=1), на десктопе явно выходим из него ниже.

  // Новый объект WebApp (в т.ч. в тестах) — начинаем с чистого состояния выхода из fullscreen.
  if (isNewWebApp) {
    exitingDesktopFullscreen = false;
  }

  // Если в BotFather для бота включён Fullscreen, клиент (в т.ч. Desktop/Web) сам открывает
  // Mini App во fullscreen и передаёт tgWebAppFullscreen=1 — тогда webApp.isFullscreen = true
  // ещё до нашего кода. На десктопе явно выходим из fullscreen, чтобы окно было обычным.
  if (
    webApp.isFullscreen &&
    isDesktop &&
    typeof webApp.exitFullscreen === 'function' &&
    (typeof webApp.isVersionAtLeast !== 'function' || webApp.isVersionAtLeast('8.0'))
  ) {
    try {
      exitingDesktopFullscreen = true;
      webApp.exitFullscreen();
    } catch {
      exitingDesktopFullscreen = false;
      // Игнорируем отказ на клиентах, где выход из полноэкранного режима не поддерживается.
    }
  }

  if (isNewWebApp) {
    boundWebApp = webApp;
    const syncInsets = () => {
      if (!webApp.isFullscreen) {
        exitingDesktopFullscreen = false;
      }
      applySafeAreaCssVars(webApp);
    };
    webApp.onEvent?.('safeAreaChanged', syncInsets);
    webApp.onEvent?.('contentSafeAreaChanged', syncInsets);
    webApp.onEvent?.('fullscreenChanged', syncInsets);
  }

  applySafeAreaCssVars(webApp);

  return {
    isTelegramEnvironment: true,
    initData: webApp.initData ?? '',
    languageCode: webApp.initDataUnsafe?.user?.language_code ?? null,
  };
}
