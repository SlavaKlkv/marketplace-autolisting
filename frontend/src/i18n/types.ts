/** Типы и вспомогательные функции словарей UI-локализации. */
export type UiLocale = 'ru' | 'en' | 'zh-CN';

export type LocaleEntry = Record<UiLocale, string>;

export type LocaleDictionary = Record<string, LocaleEntry>;

export function pickLocale(dict: LocaleDictionary, locale: UiLocale): Record<string, string> {
  return Object.fromEntries(Object.entries(dict).map(([key, values]) => [key, values[locale]]));
}
