export interface CategorySuggestionItem {
  code: string;
  path: string;
  origin: string;
  source_domain?: string | null;
}

/** Локализованные пути вариантов категории: `{индекс варианта: переведённый путь}`. */
export type LocalizedCategorySuggestions = Record<string, string>;

export function readCategorySuggestions(
  payload: Record<string, unknown>,
  localizedPaths?: LocalizedCategorySuggestions | null,
): CategorySuggestionItem[] {
  const category = payload.category;
  if (!category || typeof category !== 'object' || Array.isArray(category)) return [];
  const raw = (category as Record<string, unknown>).suggestions;
  if (!Array.isArray(raw)) return [];
  const items: CategorySuggestionItem[] = [];
  raw.forEach((item, index) => {
    if (!item || typeof item !== 'object') return;
    const typed = item as Record<string, unknown>;
    const basePath = typeof typed.path === 'string' ? typed.path : '';
    if (!basePath) return;
    const translated = localizedPaths?.[String(index)]?.trim();
    items.push({
      code: typeof typed.code === 'string' ? typed.code : '',
      origin: typeof typed.origin === 'string' ? typed.origin : '',
      source_domain: typeof typed.source_domain === 'string' ? typed.source_domain : null,
      path: translated || basePath,
    });
  });
  return items;
}

/** Достаёт локализованные пути вариантов категории из полей активной локали. */
export function readLocalizedCategorySuggestions(
  locale: { fields?: Record<string, unknown> } | undefined,
): LocalizedCategorySuggestions | null {
  const raw = locale?.fields?.category_suggestions;
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
  const result: LocalizedCategorySuggestions = {};
  for (const [key, value] of Object.entries(raw as Record<string, unknown>)) {
    if (typeof value === 'string' && value.trim()) {
      result[key] = value.trim();
    }
  }
  return Object.keys(result).length > 0 ? result : null;
}
