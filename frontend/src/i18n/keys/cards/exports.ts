/** Card i18n keys — exports domain. */
import type { LocaleDictionary } from '../../types';

export const cardExportsKeys = {
  exportsHeading: {
    ru: 'Экспорт карточек',
    en: 'Export cards',
    'zh-CN': '导出商品卡',
  },
  exportsRun: {
    ru: 'Экспортировать',
    en: 'Export',
    'zh-CN': '导出',
  },
  exportsRefresh: {
    ru: 'Обновить экспорт',
    en: 'Refresh export',
    'zh-CN': '更新导出',
  },
  exportsEmpty: {
    ru: 'Экспортов пока нет',
    en: 'No exports yet',
    'zh-CN': '暂无导出',
  },
  exportsDownload: {
    ru: 'Скачать',
    en: 'Download',
    'zh-CN': '下载',
  },
  exportsCreated: {
    ru: 'Экспорт создан',
    en: 'Export created',
    'zh-CN': '导出已创建',
  },
  exportsUpdated: {
    ru: 'Новые файлы экспорта созданы',
    en: 'New export files created',
    'zh-CN': '已生成新的导出文件',
  },
  exportsUpToDate: {
    ru: 'Экспорт уже актуален — изменений в карточках нет',
    en: 'Export is already up to date — no card changes',
    'zh-CN': '导出已是最新 — 商品卡无变更',
  },
  exportsError: {
    ru: 'Не удалось обновить экспорт',
    en: 'Failed to update export',
    'zh-CN': '无法更新导出',
  },
} satisfies LocaleDictionary;
