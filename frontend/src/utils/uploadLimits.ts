import type { SystemLimits } from '../api/meta';
import i18n from '../i18n';

/** Байт в MiB/GiB — как считает backend (1024 * 1024). */
const MIB = 1024 * 1024;
const GIB = 1024 * MIB;

/** Лимит размера одного файла в байтах. */
export function maxFileSizeBytes(limits: SystemLimits): number {
  return limits.max_file_size_mib * MIB;
}

/** Суммарный лимит размера всех файлов задачи в байтах. */
export function maxTaskSizeBytes(limits: SystemLimits): number {
  return limits.max_task_size_gib * GIB;
}

/** Суммарный размер списка файлов в байтах. */
export function totalFilesSize(files: File[]): number {
  return files.reduce((sum, file) => sum + file.size, 0);
}

/** Человекочитаемый лимит в ГБ: целое число без дробной части, иначе один знак. */
export function formatLimitGiB(gib: number, locale = 'ru'): string {
  const amount = Number.isInteger(gib) ? `${gib}` : gib.toFixed(1);
  return `${amount} ${i18n.t('sizeUnitGiB', { lng: locale })}`;
}
