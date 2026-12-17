/** Типы и вспомогательные функции словарей UI-локализации. */
type UiLocale = 'ru' | 'en' | 'zh-CN';

type LocaleEntry = Record<UiLocale, string>;

export type LocaleDictionary = Record<string, LocaleEntry>;

export type LocalizedNotice = string | { key: string; options?: Record<string, number> };

export function pickLocale(dict: LocaleDictionary, locale: UiLocale): Record<string, string> {
  return Object.fromEntries(Object.entries(dict).map(([key, values]) => [key, values[locale]]));
}
