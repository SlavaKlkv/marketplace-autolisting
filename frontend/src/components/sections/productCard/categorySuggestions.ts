export interface CategorySuggestionItem {
  code: string;
  path: string;
  origin: string;
  source_domain?: string | null;
}

export function readCategorySuggestions(
  payload: Record<string, unknown>,
): CategorySuggestionItem[] {
  const category = payload.category;
  if (!category || typeof category !== 'object' || Array.isArray(category)) return [];
  const raw = (category as Record<string, unknown>).suggestions;
  if (!Array.isArray(raw)) return [];
  return raw.filter(
    (item): item is CategorySuggestionItem =>
      Boolean(item) &&
      typeof item === 'object' &&
      typeof (item as Record<string, unknown>).path === 'string' &&
      Boolean((item as Record<string, unknown>).path),
  );
}
