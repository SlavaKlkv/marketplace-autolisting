import type { SystemLimits } from '../api/meta';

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
export function formatLimitGiB(gib: number): string {
  return Number.isInteger(gib) ? `${gib} ГБ` : `${gib.toFixed(1)} ГБ`;
}
