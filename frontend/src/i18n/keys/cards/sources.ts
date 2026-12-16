/** Card i18n keys — sources domain. */
import type { LocaleDictionary } from '../../types';

export const cardSourcesKeys = {
  cardSourcesTitle: {
    ru: 'Источник',
    en: 'Source',
    'zh-CN': '来源',
  },
  cardSourcesTitlePlural: {
    ru: 'Источники ({{count}})',
    en: 'Sources ({{count}})',
    'zh-CN': '来源 ({{count}})',
  },
  cardSourcePreviewHint: {
    ru: 'Открыть предпросмотр в этом окне',
    en: 'Open preview in this window',
    'zh-CN': '在当前窗口预览',
  },
  cardSourceOpenFile: {
    ru: 'Скачать оригинал',
    en: 'Download original',
    'zh-CN': '下载原文件',
  },
  cardSourceExpired: {
    ru: 'Исходный файл удалён по сроку хранения.',
    en: 'The original file has expired and was removed.',
    'zh-CN': '原始文件已过期并被自动清理。',
  },
  cardSourceTruncated: {
    ru: 'Показан фрагмент файла. Скачайте оригинал, чтобы увидеть полностью.',
    en: 'Showing a portion of the file. Download the original to view everything.',
    'zh-CN': '仅显示部分内容，请下载原文件查看完整内容。',
  },
  cardSourcePageShort: {
    ru: 'стр. {{page}}',
    en: 'p. {{page}}',
    'zh-CN': '第 {{page}} 页',
  },
  cardSourceSheetShort: {
    ru: 'лист «{{sheet}}»',
    en: 'sheet "{{sheet}}"',
    'zh-CN': '工作表「{{sheet}}」',
  },
  cardSourcePdfMobileHint: {
    ru: 'На мобильном устройстве PDF удобнее открыть в отдельном окне или скачать.',
    en: 'On mobile, it is easier to open the PDF in a new tab or download it.',
    'zh-CN': '在移动设备上，建议在新窗口中打开或下载 PDF。',
  },
  cardSourceOpenInNewTab: {
    ru: 'Открыть PDF в новом окне',
    en: 'Open PDF in a new tab',
    'zh-CN': '在新窗口中打开 PDF',
  },
  cardSourcePreviewError: {
    ru: 'Не удалось загрузить предпросмотр исходного файла.',
    en: 'Failed to load source file preview.',
    'zh-CN': '无法加载源文件预览。',
  },
  cardSourceImageAlt: {
    ru: 'Изображение {{index}} из документа {{filename}}',
    en: 'Image {{index}} from {{filename}}',
    'zh-CN': '文档 {{filename}} 中的第 {{index}} 张图片',
  },
  cardSourceImageError: {
    ru: 'Изображение недоступно',
    en: 'Image is unavailable',
    'zh-CN': '图片不可用',
  },
  cardSourceLocationsShowMore: {
    ru: 'Ещё {{count}}',
    en: '+{{count}} more',
    'zh-CN': '还有 {{count}} 项',
  },
  cardSourceLocationsShowLess: {
    ru: 'Свернуть',
    en: 'Collapse',
    'zh-CN': '收起',
  },
  extractionRouteDeterministic: {
    ru: 'Извлечено напрямую',
    en: 'Direct extract',
    'zh-CN': '直接提取',
  },
  extractionRouteDeterministicHint: {
    ru: 'Высокое доверие: извлечено напрямую из таблицы или текстового слоя',
    en: 'High trust: extracted directly from table or text layer',
    'zh-CN': '高可信度：直接从表格或文本层提取',
  },
  extractionRouteOcr: {
    ru: 'Отсканировано',
    en: 'Scanned',
    'zh-CN': '扫描识别',
  },
  extractionRouteOcrHint: {
    ru: 'Распознано со скана или фото — стоит сверить цифры и артикулы',
    en: 'Recognized from scan or photo — check numbers and SKUs',
    'zh-CN': '从扫描件或图片识别，建议核对数字与货号',
  },
  extractionRouteLlm: {
    ru: 'Распознано ИИ',
    en: 'AI vision',
    'zh-CN': 'AI 识别',
  },
  extractionRouteLlmHint: {
    ru: 'Требует проверки: распознано ИИ с изображения, возможны неточности',
    en: 'Needs verification: extracted by AI from image, may contain inaccuracies',
    'zh-CN': '需核对：由 AI 从图像识别，可能存在误差',
  },
} satisfies LocaleDictionary;
