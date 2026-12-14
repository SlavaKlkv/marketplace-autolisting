/** Ключи навигации, темы, шагов мастера и загрузки файлов. */
import type { LocaleDictionary } from '../types';

export const navigationKeys = {
  // Базовые заголовки приложения и формы загрузки
  appTitle: {
    ru: 'MP AutoListing',
    en: 'MP AutoListing',
    'zh-CN': 'MP AutoListing',
  },
  appSubtitle: {
    ru: 'Карточки для маркетплейсов',
    en: 'Marketplace product cards',
    'zh-CN': '快速生成商品卡',
  },
  navMiniApp: {
    ru: 'Мастер',
    en: 'Wizard',
    'zh-CN': '向导',
  },
  navAdmin: {
    ru: 'Дашборд',
    en: 'Dashboard',
    'zh-CN': '仪表盘',
  },
  miniAppHeading: {
    ru: 'Загрузите каталог или прайс-лист',
    en: 'Upload your catalog or price list',
    'zh-CN': '上传商品目录或价格表',
  },
  miniAppDescription: {
    ru: 'Обработаем файлы, сформируем и дополним карточки, а после вашей проверки — разместим на маркетплейсе.',
    en: 'We process your files, build and enrich product cards, and publish them after your review.',
    'zh-CN': '处理文件、生成并完善商品卡，经您确认后发布到平台。',
  },
  adminHeading: {
    ru: 'Мониторинг обработок',
    en: 'Processing monitor',
    'zh-CN': '处理监控',
  },
  adminDescription: {
    ru: 'Статусы загрузок, шаги пайплайна, использование ИИ, качество извлечения и перезапуск упавших этапов.',
    en: 'Upload statuses, pipeline steps, AI usage, extraction quality, and retries for failed stages.',
    'zh-CN': '上传状态、流水线步骤、AI 使用情况、提取质量以及失败阶段重试。',
  },
  uploadFilesLabel: {
    ru: 'Каталог или прайс-лист',
    en: 'Catalog or price list',
    'zh-CN': '商品目录或价格表',
  },
  uploadFilesAddMore: {
    ru: 'Добавить ещё файлы',
    en: 'Add more files',
    'zh-CN': '继续添加文件',
  },
  uploadFilesClear: {
    ru: 'Очистить список',
    en: 'Clear list',
    'zh-CN': '清空列表',
  },
  uploadFileRemoveAria: {
    ru: 'Убрать файл {{name}}',
    en: 'Remove file {{name}}',
    'zh-CN': '移除文件 {{name}}',
  },
  uploadUnsupportedTitle: {
    ru: 'Эти файлы не добавлены: формат не поддерживается',
    en: 'These files were not added: unsupported format',
    'zh-CN': '以下文件未添加：格式不受支持',
  },
  uploadUnsupportedHint: {
    ru: 'Остальные файлы можно загрузить.',
    en: 'You can upload the remaining files.',
    'zh-CN': '其余文件仍可上传。',
  },
  taskInstructionsLabel: {
    ru: 'Пожелания к карточкам',
    en: 'Notes for cards',
    'zh-CN': '生成要求',
  },
  taskInstructionsPlaceholder: {
    ru: 'Например: короткие заголовки, деловой стиль, в буллитах — размеры и комплектация',
    en: 'e.g. concise titles, business tone, dimensions and contents in bullet points',
    'zh-CN': '例如：标题简洁、商务风格、要点中列出尺寸和配置',
  },
  uploadSubmit: {
    ru: 'Создать карточки',
    en: 'Create cards',
    'zh-CN': '生成商品卡',
  },
  uploadSelectFiles: {
    ru: 'Добавьте хотя бы один файл каталога',
    en: 'Add at least one catalog file',
    'zh-CN': '请至少添加一个目录文件',
  },
  uploadFailed: {
    ru: 'Не удалось загрузить файлы. Проверьте соединение и попробуйте снова.',
    en: 'Could not upload files. Please check your connection and try again.',
    'zh-CN': '上传失败，请检查网络后重试。',
  },
  localeLabel: {
    ru: 'Язык',
    en: 'Language',
    'zh-CN': '语言',
  },

  // Навигация и тема
  navLabel: {
    ru: 'Режим работы',
    en: 'Workspace mode',
    'zh-CN': '工作模式',
  },
  themeGroupLabel: {
    ru: 'Тема оформления',
    en: 'Color theme',
    'zh-CN': '主题模式',
  },
  themeDark: {
    ru: 'Тёмная тема',
    en: 'Dark theme',
    'zh-CN': '深色主题',
  },
  themeLight: {
    ru: 'Светлая тема',
    en: 'Light theme',
    'zh-CN': '浅色主题',
  },
  themeSystem: {
    ru: 'Как в системе',
    en: 'System theme',
    'zh-CN': '跟随系统',
  },

  // Шаги сценария продавца
  stepUpload: {
    ru: 'Загрузка каталога',
    en: 'Upload catalog',
    'zh-CN': '上传目录',
  },
  stepProcessing: {
    ru: 'Подготовка карточек',
    en: 'Preparing cards',
    'zh-CN': '生成商品卡',
  },
  stepReview: {
    ru: 'Проверка и размещение',
    en: 'Review & publish',
    'zh-CN': '核对并发布',
  },

  // Шаг 1: Загрузка
  dropzoneTitle: {
    ru: 'Перетащите каталог или прайс-лист сюда',
    en: 'Drop your catalog or price list here',
    'zh-CN': '将商品目录或价格表拖放到此处',
  },
  dropzoneHint: {
    ru: 'или нажмите, чтобы выбрать файлы с устройства',
    en: 'or click to choose files from your device',
    'zh-CN': '或点击从设备选择文件',
  },
  dropzoneAction: {
    ru: 'Выбрать файлы',
    en: 'Choose files',
    'zh-CN': '选择文件',
  },
  formatsLine: {
    ru: 'Форматы: {{formats}}',
    en: 'Formats: {{formats}}',
    'zh-CN': '支持格式：{{formats}}',
  },
  limitsLine: {
    ru: 'Лимиты: до {{maxFileSize}} МБ на файл · до {{maxFiles}} файлов · PDF до {{maxPdfPages}} стр.',
    en: 'Limits: up to {{maxFileSize}} MiB/file · up to {{maxFiles}} files · PDF up to {{maxPdfPages}} pages',
    'zh-CN':
      '限制：单文件 ≤ {{maxFileSize}} MiB · ≤ {{maxFiles}} 个文件 · PDF ≤ {{maxPdfPages}} 页',
  },
  instructionsToggle: {
    ru: 'Добавить пожелания к карточкам (необязательно)',
    en: 'Add notes for card generation (optional)',
    'zh-CN': '添加生成要求（可选）',
  },
  recentUploadsTitle: {
    ru: 'Недавние загрузки',
    en: 'Recent uploads',
    'zh-CN': '最近上传',
  },
  recentFilesCount: {
    ru: 'Файлов: {{count}}',
    en: '{{count}} file(s)',
    'zh-CN': '{{count}} 个文件',
  },
  uploadNewCatalog: {
    ru: 'Загрузить новый каталог',
    en: 'Upload another catalog',
    'zh-CN': '上传新目录',
  },
  backToUpload: {
    ru: 'Назад к загрузке',
    en: 'Back to upload',
    'zh-CN': '返回上传',
  },
  errorBoundaryEyebrow: {
    ru: 'Ошибка рендеринга',
    en: 'Render error',
    'zh-CN': '渲染错误',
  },
  errorBoundaryTitle: {
    ru: 'Произошла ошибка интерфейса',
    en: 'Something went wrong in the interface',
    'zh-CN': '界面发生错误',
  },
  errorBoundaryFallback: {
    ru: 'Неизвестная ошибка интерфейса',
    en: 'Unknown interface error',
    'zh-CN': '未知界面错误',
  },
  errorBoundaryReload: {
    ru: 'Перезагрузить',
    en: 'Reload',
    'zh-CN': '重新加载',
  },
  errorBoundaryContinue: {
    ru: 'Попробовать продолжить',
    en: 'Try to continue',
    'zh-CN': '尝试继续',
  },
} satisfies LocaleDictionary;
