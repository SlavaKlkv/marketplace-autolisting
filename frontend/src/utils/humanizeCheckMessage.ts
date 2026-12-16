import type { TFunction } from 'i18next';

/** Заменяет сырые технические имена полей («title», «price» и т.п.) в текстах проверок. */
export function humanizeCheckMessage(message: string, t: TFunction): string {
  const fieldMap: Record<string, string> = {
    title: t('factLabelTitle'),
    description: t('factLabelDescription'),
    price: t('factLabelPrice'),
    category: t('factLabelCategory'),
    sku: t('factLabelSku'),
    brand: t('factLabelBrand'),
  };
  return message.replace(/«([a-zA-Z_]+)»|"([a-zA-Z_]+)"|'([a-zA-Z_]+)'/g, (full, a, b, c) => {
    const key = String(a ?? b ?? c).toLowerCase();
    const label = fieldMap[key];
    return label ? `«${label}»` : full;
  });
}
