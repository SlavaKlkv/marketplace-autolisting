/**
 * Форматирование денежной суммы по числу знаков после запятой валюты (ISO 4217).
 * Убирает лишние нули (100000.000000 → 100000), сохраняет значащие дробные знаки.
 */

function parseAmount(raw: string): { value: number; decimals: number } | null {
  const trimmed = raw.trim().replace(/\s+/g, '').replace(',', '.');
  if (!trimmed || !/^\d+(?:\.\d+)?$/.test(trimmed)) {
    return null;
  }
  const dot = trimmed.indexOf('.');
  const decimals = dot >= 0 ? trimmed.length - dot - 1 : 0;
  const value = Number(trimmed);
  if (!Number.isFinite(value) || value < 0) {
    return null;
  }
  return { value, decimals };
}

/**
 * Приводит строку суммы к виду без хвостовых нулей и не длиннее minor_units валюты.
 * Невалидная строка возвращается без изменений (пусть её подсветит валидация формы).
 */
export function formatMoneyAmount(
  raw: string | null | undefined,
  currency: string | null | undefined,
  minorUnitsByCode: Record<string, number> = {},
): string {
  const text = (raw ?? '').trim();
  if (!text) {
    return '';
  }
  const parsed = parseAmount(text);
  if (!parsed) {
    return text;
  }
  const digits = minorUnitsByCode[(currency ?? '').trim().toUpperCase()] ?? 2;
  const fixed = parsed.value.toFixed(digits);
  const dot = fixed.indexOf('.');
  const normalized = dot >= 0 ? fixed.replace(/0+$/, '').replace(/\.$/, '') : fixed;
  return normalized || '0';
}
