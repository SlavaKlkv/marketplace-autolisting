import { formatMoneyAmount } from '../../../utils/moneyAmount';

export function convertAmountByFx(
  amountRaw: string,
  fromCurrency: string,
  toCurrency: string,
  fxBase: string | null | undefined,
  fxRates: Record<string, string> | null | undefined,
  minorUnitsByCode: Record<string, number>,
): string | null {
  if (!amountRaw.trim() || !fromCurrency || !toCurrency || fromCurrency === toCurrency) {
    return null;
  }
  const normalized = Number(amountRaw.trim().replace(/\s+/g, '').replace(',', '.'));
  if (!Number.isFinite(normalized) || normalized < 0 || !fxRates) {
    return null;
  }
  const from = fromCurrency.toUpperCase();
  const to = toCurrency.toUpperCase();
  const base = fxBase?.toUpperCase();
  let rate: number | null = null;
  if (base === from && fxRates[to]) {
    rate = Number(fxRates[to]);
  } else if (fxRates[from] && fxRates[to]) {
    const fromRate = Number(fxRates[from]);
    const toRate = Number(fxRates[to]);
    if (Number.isFinite(fromRate) && fromRate > 0 && Number.isFinite(toRate) && toRate > 0) {
      rate = toRate / fromRate;
    }
  }
  if (rate === null || !Number.isFinite(rate) || rate <= 0) {
    return null;
  }
  const digits = minorUnitsByCode[to] ?? 2;
  return formatMoneyAmount((normalized * rate).toFixed(digits), to, minorUnitsByCode);
}
