/** Ресурсы локализации интерфейса (`ui_locale`: ru, en, zh-CN), независимые от языка карточек. */
import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';

const sharedReviewKeys = {
  reviewHeading: {
    ru: 'Согласование карточек',
    en: 'Card review',
    'zh-CN': '卡片审核',
  },
  jobIdLabel: {
    ru: 'ID задачи',
    en: 'Job ID',
    'zh-CN': '任务 ID',
  },
  jobIdPlaceholder: {
    ru: 'Вставьте UUID задачи',
    en: 'Paste job UUID',
    'zh-CN': '粘贴任务 UUID',
  },
  loadJob: {
    ru: 'Загрузить',
    en: 'Load',
    'zh-CN': '加载',
  },
  progressLabel: {
    ru: 'Прогресс',
    en: 'Progress',
    'zh-CN': '进度',
  },
  progressDetails: {
    ru: 'Этапы OK {{succeeded}} / ошибки {{failed}} · карточки {{approved}}/{{cards}}',
    en: 'Stages OK {{succeeded}} / failed {{failed}} · cards {{approved}}/{{cards}}',
    'zh-CN': '阶段成功 {{succeeded}} / 失败 {{failed}} · 卡片 {{approved}}/{{cards}}',
  },
  cardsListLabel: {
    ru: 'Карточки задачи',
    en: 'Job cards',
    'zh-CN': '任务卡片',
  },
  bulkApprove: {
    ru: 'Одобрить выбранные',
    en: 'Approve selected',
    'zh-CN': '批准所选',
  },
  bulkReject: {
    ru: 'Отклонить выбранные',
    en: 'Reject selected',
    'zh-CN': '拒绝所选',
  },
  openCard: {
    ru: 'Открыть',
    en: 'Open',
    'zh-CN': '打开',
  },
  sideBySideHeading: {
    ru: 'Side-by-side Review',
    en: 'Side-by-side Review',
    'zh-CN': '对照审核',
  },
  originalColumn: {
    ru: 'Оригинал',
    en: 'Original',
    'zh-CN': '原文',
  },
  localizedColumn: {
    ru: 'Локализация',
    en: 'Localized',
    'zh-CN': '本地化',
  },
  originalMarker: {
    ru: 'Оригинал',
    en: 'Original',
    'zh-CN': '原文',
  },
  approveCard: {
    ru: 'Одобрить',
    en: 'Approve',
    'zh-CN': '批准',
  },
  rejectCard: {
    ru: 'Отклонить',
    en: 'Reject',
    'zh-CN': '拒绝',
  },
  enrichmentHeading: {
    ru: 'Кандидаты обогащения',
    en: 'Enrichment candidates',
    'zh-CN': '富集候选',
  },
  enrichmentEmpty: {
    ru: 'Нет кандидатов',
    en: 'No candidates',
    'zh-CN': '暂无候选',
  },
  acceptSuitable: {
    ru: 'Принять все подходящие',
    en: 'Accept all suitable',
    'zh-CN': '接受全部合适项',
  },
  mediaHeading: {
    ru: 'Медиа',
    en: 'Media',
    'zh-CN': '媒体',
  },
  mediaEmpty: {
    ru: 'Медиа отсутствуют',
    en: 'No media',
    'zh-CN': '暂无媒体',
  },
  mediaPrimary: {
    ru: 'основное',
    en: 'primary',
    'zh-CN': '主图',
  },
  mediaExcluded: {
    ru: 'исключено',
    en: 'excluded',
    'zh-CN': '已排除',
  },
  readinessHeading: {
    ru: 'Marketplace Listing Readiness',
    en: 'Marketplace Listing Readiness',
    'zh-CN': '上架就绪检查',
  },
  readinessReady: {
    ru: 'Готово',
    en: 'Ready',
    'zh-CN': '就绪',
  },
  readinessBlocked: {
    ru: 'Есть блокеры',
    en: 'Blocked',
    'zh-CN': '存在阻断项',
  },
  clarificationHeading: {
    ru: 'Уточнения',
    en: 'Clarifications',
    'zh-CN': '澄清问题',
  },
  clarificationAnswerPlaceholder: {
    ru: 'Ответ',
    en: 'Answer',
    'zh-CN': '回答',
  },
  sendAnswer: {
    ru: 'Ответить',
    en: 'Answer',
    'zh-CN': '提交回答',
  },
  freeRequestLabel: {
    ru: 'Свободный текстовый запрос',
    en: 'Free-text request',
    'zh-CN': '自由文本请求',
  },
  sendRequest: {
    ru: 'Отправить запрос',
    en: 'Send request',
    'zh-CN': '发送请求',
  },
  staleApproval: {
    ru: 'Устаревшая версия: обновите карточку и повторите согласование',
    en: 'Stale version: refresh the card and retry approval',
    'zh-CN': '版本过期：请刷新卡片后重试',
  },
  adminTokenLabel: {
    ru: 'Admin token',
    en: 'Admin token',
    'zh-CN': '管理令牌',
  },
  adminTokenPlaceholder: {
    ru: 'X-Admin-Token (пусто в DEV)',
    en: 'X-Admin-Token (empty in DEV)',
    'zh-CN': 'X-Admin-Token（开发环境可空）',
  },
  adminLoadJobs: {
    ru: 'Загрузить задачи',
    en: 'Load jobs',
    'zh-CN': '加载任务',
  },
  adminJobsHeading: {
    ru: 'Задачи',
    en: 'Jobs',
    'zh-CN': '任务列表',
  },
  adminJobsEmpty: {
    ru: 'Список пуст — загрузите задачи',
    en: 'Empty — load jobs first',
    'zh-CN': '列表为空 — 请先加载任务',
  },
  adminOpenJob: {
    ru: 'Открыть',
    en: 'Open',
    'zh-CN': '打开',
  },
  adminJobDetailHeading: {
    ru: 'Диагностика задачи',
    en: 'Job diagnostics',
    'zh-CN': '任务诊断',
  },
  adminRestartFailed: {
    ru: 'Перезапустить неуспешные',
    en: 'Restart failed scopes',
    'zh-CN': '重启失败范围',
  },
  adminStagesHeading: {
    ru: 'Этапы',
    en: 'Stages',
    'zh-CN': '阶段',
  },
  adminIssuesHeading: {
    ru: 'ProcessingIssue',
    en: 'ProcessingIssue',
    'zh-CN': 'ProcessingIssue',
  },
  adminIssuesEmpty: {
    ru: 'Инцидентов нет',
    en: 'No issues',
    'zh-CN': '暂无问题',
  },
  adminEvidenceHeading: {
    ru: 'FieldEvidence',
    en: 'FieldEvidence',
    'zh-CN': 'FieldEvidence',
  },
  adminPricesHeading: {
    ru: 'PriceObservation',
    en: 'PriceObservation',
    'zh-CN': 'PriceObservation',
  },
  adminPricesEmpty: {
    ru: 'Цен нет',
    en: 'No prices',
    'zh-CN': '暂无价格',
  },
  adminJobIdLabel: {
    ru: 'ID задачи для диагностики',
    en: 'Job ID for diagnostics',
    'zh-CN': '诊断用任务 ID',
  },
  adminJobsLoaded: {
    ru: 'Загружено задач: {{count}}',
    en: 'Loaded jobs: {{count}}',
    'zh-CN': '已加载任务：{{count}}',
  },
  adminRestarted: {
    ru: 'Перезапущено этапов: {{count}}',
    en: 'Restarted stages: {{count}}',
    'zh-CN': '已重启阶段：{{count}}',
  },
  adminLoadFailed: {
    ru: 'Не удалось загрузить данные админ-панели',
    en: 'Failed to load admin data',
    'zh-CN': '管理面板加载失败',
  },
} as const;

function pick(locale: 'ru' | 'en' | 'zh-CN') {
  return Object.fromEntries(
    Object.entries(sharedReviewKeys).map(([key, values]) => [key, values[locale]]),
  );
}

const resources = {
  ru: {
    translation: {
      appTitle: 'Marketplace AutoListing',
      appSubtitle: 'Загрузка каталогов, проверка карточек и подготовка к публикации',
      navMiniApp: 'Mini App',
      navAdmin: 'Админ-панель',
      miniAppHeading: 'Рабочая область загрузки (Mini App)',
      miniAppDescription:
        'Прямая загрузка материалов в S3 quarantine, дополнительные инструкции к задаче и согласование карточек.',
      adminHeading: 'Внутренняя панель диагностики обработки',
      adminDescription:
        'Мониторинг этапов, источников, DocumentBlock, FieldEvidence, ProcessingIssue и адресный повтор этапов.',
      supportedFormatsLabel: 'Поддерживаемые форматы',
      limitsLabel: 'Лимиты загрузки MVP',
      limitsSummary:
        '≤ {{maxFileSize}} MiB / файл · ≤ {{maxTaskSize}} GiB / задача · ≤ {{maxFiles}} файлов · ≤ {{maxPdfPages}} стр. PDF',
      uploadFilesLabel: 'Файлы задачи',
      uploadFilesPlaceholder: 'Выберите несколько файлов',
      taskInstructionsLabel: 'Дополнительные инструкции',
      taskInstructionsPlaceholder: 'Необязательные правила обработки для этой задачи',
      uploadSubmit: 'Создать задачу и загрузить',
      uploadSelectFiles: 'Выберите хотя бы один файл',
      uploadSuccess: 'Загружено файлов: {{count}}. Задача {{jobId}}',
      uploadFailed: 'Не удалось выполнить загрузку',
      apiOnline: 'API подключён',
      apiOffline: 'Автономный предпросмотр (API не запущен)',
      localeLabel: 'Язык интерфейса',
      ...pick('ru'),
    },
  },
  en: {
    translation: {
      appTitle: 'Marketplace AutoListing',
      appSubtitle: 'Catalog ingestion, product card review, and marketplace readiness',
      navMiniApp: 'Mini App',
      navAdmin: 'Admin Panel',
      miniAppHeading: 'Upload & Review Workspace (Mini App)',
      miniAppDescription:
        'Direct upload to S3 quarantine, task instructions, and versioned card approval.',
      adminHeading: 'Internal Processing Diagnostics Panel',
      adminDescription:
        'Stage run monitoring, sources, DocumentBlock, FieldEvidence, ProcessingIssue, and targeted retries.',
      supportedFormatsLabel: 'Supported Formats',
      limitsLabel: 'MVP Upload Limits',
      limitsSummary:
        '≤ {{maxFileSize}} MiB / file · ≤ {{maxTaskSize}} GiB / job · ≤ {{maxFiles}} files · ≤ {{maxPdfPages}} PDF pages',
      uploadFilesLabel: 'Task files',
      uploadFilesPlaceholder: 'Select multiple files',
      taskInstructionsLabel: 'Task instructions',
      taskInstructionsPlaceholder: 'Optional processing rules for this job',
      uploadSubmit: 'Create job and upload',
      uploadSelectFiles: 'Select at least one file',
      uploadSuccess: 'Uploaded files: {{count}}. Job {{jobId}}',
      uploadFailed: 'Upload failed',
      apiOnline: 'API connected',
      apiOffline: 'Standalone preview (API offline)',
      localeLabel: 'Interface language',
      ...pick('en'),
    },
  },
  'zh-CN': {
    translation: {
      appTitle: 'Marketplace AutoListing',
      appSubtitle: '目录导入、商品卡片审核与平台发布准备',
      navMiniApp: '小程序',
      navAdmin: '管理诊断台',
      miniAppHeading: '文件上传与卡片审核工作区',
      miniAppDescription: '直传 S3 隔离区、任务附加说明以及按版本确认商品卡片。',
      adminHeading: '内部处理诊断面板',
      adminDescription: '阶段运行监控、来源文档、DocumentBlock、FieldEvidence 与定向重试。',
      supportedFormatsLabel: '支持的文件格式',
      limitsLabel: 'MVP 上传限制',
      limitsSummary:
        '≤ {{maxFileSize}} MiB / 文件 · ≤ {{maxTaskSize}} GiB / 任务 · ≤ {{maxFiles}} 个文件 · ≤ {{maxPdfPages}} 页 PDF',
      uploadFilesLabel: '任务文件',
      uploadFilesPlaceholder: '选择多个文件',
      taskInstructionsLabel: '附加说明',
      taskInstructionsPlaceholder: '可选的处理规则',
      uploadSubmit: '创建任务并上传',
      uploadSelectFiles: '请至少选择一个文件',
      uploadSuccess: '已上传 {{count}} 个文件。任务 {{jobId}}',
      uploadFailed: '上传失败',
      apiOnline: 'API 已连接',
      apiOffline: '离线预览（API 未运行）',
      localeLabel: '界面语言',
      ...pick('zh-CN'),
    },
  },
};

void i18n.use(initReactI18next).init({
  resources,
  lng: 'ru',
  fallbackLng: 'ru',
  interpolation: {
    escapeValue: false,
  },
});

export default i18n;
