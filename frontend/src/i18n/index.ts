/** Ресурсы локализации интерфейса (`ui_locale`: ru, en, zh-CN), независимые от языка карточек. */
import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';

const sharedReviewKeys = {
  reviewHeading: {
    ru: 'Проверка карточек',
    en: 'Review cards',
    'zh-CN': '核对商品卡',
  },
  reviewEmpty: {
    ru: 'После отправки файлов статус и карточки появятся здесь автоматически.',
    en: 'After you send files, status and cards appear here automatically.',
    'zh-CN': '发送文件后，状态和商品卡会自动显示在这里。',
  },
  reviewWaitingCards: {
    ru: 'Файлы приняты — карточки появятся, когда обработка дойдёт до этого шага.',
    en: 'Files received — cards will show up once processing reaches this step.',
    'zh-CN': '文件已接收 — 处理到此步骤后将显示商品卡。',
  },
  openOtherUpload: {
    ru: 'Открыть другую загрузку',
    en: 'Open another upload',
    'zh-CN': '打开其他上传',
  },
  hideOpenOther: {
    ru: 'Скрыть',
    en: 'Hide',
    'zh-CN': '收起',
  },
  jobIdLabel: {
    ru: 'Код загрузки',
    en: 'Upload code',
    'zh-CN': '上传编号',
  },
  jobIdPlaceholder: {
    ru: 'Если код уже есть — вставьте сюда',
    en: 'If you already have a code — paste it here',
    'zh-CN': '如已有编号，请粘贴到此处',
  },
  loadJob: {
    ru: 'Открыть',
    en: 'Open',
    'zh-CN': '打开',
  },
  progressLabel: {
    ru: 'Статус',
    en: 'Status',
    'zh-CN': '状态',
  },
  progressDetails: {
    ru: 'Готово {{succeeded}} · с ошибкой {{failed}} · карточки {{approved}}/{{cards}}',
    en: 'Done {{succeeded}} · failed {{failed}} · cards {{approved}}/{{cards}}',
    'zh-CN': '完成 {{succeeded}} · 失败 {{failed}} · 卡片 {{approved}}/{{cards}}',
  },
  cardsListLabel: {
    ru: 'Карточки',
    en: 'Cards',
    'zh-CN': '商品卡',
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
    ru: 'Сравнение',
    en: 'Side-by-side',
    'zh-CN': '对照查看',
  },
  originalColumn: {
    ru: 'Оригинал',
    en: 'Original',
    'zh-CN': '原文',
  },
  localizedColumn: {
    ru: 'Перевод',
    en: 'Translation',
    'zh-CN': '译文',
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
    ru: 'Предложения к карточке',
    en: 'Suggested additions',
    'zh-CN': '补充建议',
  },
  enrichmentEmpty: {
    ru: 'Пока нет предложений',
    en: 'No suggestions yet',
    'zh-CN': '暂无建议',
  },
  acceptSuitable: {
    ru: 'Принять подходящие',
    en: 'Accept suitable',
    'zh-CN': '接受合适项',
  },
  mediaHeading: {
    ru: 'Фото и файлы',
    en: 'Photos & files',
    'zh-CN': '图片与文件',
  },
  mediaEmpty: {
    ru: 'Медиа пока нет',
    en: 'No media yet',
    'zh-CN': '暂无媒体',
  },
  mediaPrimary: {
    ru: 'главное',
    en: 'main',
    'zh-CN': '主图',
  },
  mediaExcluded: {
    ru: 'скрыто',
    en: 'hidden',
    'zh-CN': '已隐藏',
  },
  readinessHeading: {
    ru: 'Готовность к публикации',
    en: 'Ready to publish',
    'zh-CN': '发布准备',
  },
  readinessReady: {
    ru: 'Готово',
    en: 'Ready',
    'zh-CN': '就绪',
  },
  readinessBlocked: {
    ru: 'Нужны правки',
    en: 'Needs fixes',
    'zh-CN': '需要修改',
  },
  clarificationHeading: {
    ru: 'Уточнения',
    en: 'Questions',
    'zh-CN': '需要确认',
  },
  clarificationAnswerPlaceholder: {
    ru: 'Ваш ответ',
    en: 'Your answer',
    'zh-CN': '您的回答',
  },
  sendAnswer: {
    ru: 'Отправить',
    en: 'Send',
    'zh-CN': '提交',
  },
  freeRequestLabel: {
    ru: 'Свой комментарий',
    en: 'Your note',
    'zh-CN': '补充说明',
  },
  sendRequest: {
    ru: 'Отправить',
    en: 'Send',
    'zh-CN': '发送',
  },
  staleApproval: {
    ru: 'Карточка обновилась — откройте её снова и повторите решение',
    en: 'The card was updated — open it again and confirm',
    'zh-CN': '卡片已更新，请重新打开后再确认',
  },
  adminTokenLabel: {
    ru: 'Токен доступа',
    en: 'Access token',
    'zh-CN': '访问令牌',
  },
  adminTokenPlaceholder: {
    ru: 'Токен (в DEV можно оставить пустым)',
    en: 'Token (can be empty in DEV)',
    'zh-CN': '令牌（开发环境可留空）',
  },
  adminLoadJobs: {
    ru: 'Показать загрузки',
    en: 'Show uploads',
    'zh-CN': '显示上传',
  },
  adminJobsHeading: {
    ru: 'Загрузки',
    en: 'Uploads',
    'zh-CN': '上传列表',
  },
  adminJobsEmpty: {
    ru: 'Пока пусто — нажмите «Показать загрузки»',
    en: 'Nothing yet — click “Show uploads”',
    'zh-CN': '暂无数据 — 请点击“显示上传”',
  },
  adminOpenJob: {
    ru: 'Открыть',
    en: 'Open',
    'zh-CN': '打开',
  },
  adminJobDetailHeading: {
    ru: 'Детали загрузки',
    en: 'Upload details',
    'zh-CN': '上传详情',
  },
  adminRestartFailed: {
    ru: 'Повторить с ошибками',
    en: 'Retry failed steps',
    'zh-CN': '重试失败步骤',
  },
  adminStagesHeading: {
    ru: 'Шаги обработки',
    en: 'Processing steps',
    'zh-CN': '处理步骤',
  },
  adminIssuesHeading: {
    ru: 'Проблемы',
    en: 'Issues',
    'zh-CN': '问题',
  },
  adminIssuesEmpty: {
    ru: 'Проблем нет',
    en: 'No issues',
    'zh-CN': '暂无问题',
  },
  adminEvidenceHeading: {
    ru: 'Источники полей',
    en: 'Field sources',
    'zh-CN': '字段来源',
  },
  adminPricesHeading: {
    ru: 'Цены',
    en: 'Prices',
    'zh-CN': '价格',
  },
  adminPricesEmpty: {
    ru: 'Цен пока нет',
    en: 'No prices yet',
    'zh-CN': '暂无价格',
  },
  adminJobIdLabel: {
    ru: 'Код загрузки',
    en: 'Upload code',
    'zh-CN': '上传编号',
  },
  adminJobsLoaded: {
    ru: 'Найдено загрузок: {{count}}',
    en: 'Uploads found: {{count}}',
    'zh-CN': '找到上传：{{count}}',
  },
  adminRestarted: {
    ru: 'Повторено шагов: {{count}}',
    en: 'Retried steps: {{count}}',
    'zh-CN': '已重试步骤：{{count}}',
  },
  adminLoadFailed: {
    ru: 'Не удалось загрузить данные панели',
    en: 'Could not load admin data',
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
      appTitle: 'MP AutoListing',
      appSubtitle: 'Загрузите каталог — мы подготовим карточки к публикации',
      navMiniApp: 'Загрузка',
      navAdmin: 'Админка',
      miniAppHeading: 'Загрузка каталога',
      miniAppDescription:
        'Пришлите файлы каталога, при желании добавьте пояснения — дальше можно проверить готовые карточки.',
      adminHeading: 'Панель оператора',
      adminDescription: 'Статус обработок, проблемы и повтор шагов с ошибкой.',
      supportedFormatsLabel: 'Подходящие форматы',
      limitsLabel: 'Ограничения',
      limitsSummary:
        'до {{maxFileSize}} МБ на файл · до {{maxTaskSize}} ГБ за раз · до {{maxFiles}} файлов · до {{maxPdfPages}} стр. PDF',
      uploadFilesLabel: 'Файлы каталога',
      uploadFilesPlaceholder: 'Выберите один или несколько файлов',
      uploadFilesAddMore: 'Добавить ещё файлы',
      uploadFilesClear: 'Очистить список',
      uploadFileRemoveAria: 'Убрать файл {{name}}',
      taskInstructionsLabel: 'Пояснения к обработке',
      taskInstructionsPlaceholder:
        'Например: какие бренды важнее, что пропустить, как называть товары',
      uploadSubmit: 'Отправить файлы',
      uploadSelectFiles: 'Добавьте хотя бы один файл',
      uploadSuccess: 'Готово: отправлено {{count}} файл(ов). Статус ниже.',
      uploadFailed: 'Не удалось отправить файлы',
      localeLabel: 'Язык',
      ...pick('ru'),
    },
  },
  en: {
    translation: {
      appTitle: 'MP AutoListing',
      appSubtitle: 'Upload a catalog — we prepare listing-ready product cards',
      navMiniApp: 'Upload',
      navAdmin: 'Admin',
      miniAppHeading: 'Upload catalog',
      miniAppDescription:
        'Send your catalog files, add optional notes, then review the product cards we prepare.',
      adminHeading: 'Operator panel',
      adminDescription: 'Processing status, issues, and retries for failed steps.',
      supportedFormatsLabel: 'Accepted formats',
      limitsLabel: 'Limits',
      limitsSummary:
        'up to {{maxFileSize}} MiB per file · {{maxTaskSize}} GiB per upload · {{maxFiles}} files · {{maxPdfPages}} PDF pages',
      uploadFilesLabel: 'Catalog files',
      uploadFilesPlaceholder: 'Choose one or more files',
      uploadFilesAddMore: 'Add more files',
      uploadFilesClear: 'Clear list',
      uploadFileRemoveAria: 'Remove file {{name}}',
      taskInstructionsLabel: 'Processing notes',
      taskInstructionsPlaceholder: 'e.g. which brands matter, what to skip, how to name products',
      uploadSubmit: 'Send files',
      uploadSelectFiles: 'Add at least one file',
      uploadSuccess: 'Done: sent {{count}} file(s). See status below.',
      uploadFailed: 'Could not send files',
      localeLabel: 'Language',
      ...pick('en'),
    },
  },
  'zh-CN': {
    translation: {
      appTitle: 'MP AutoListing',
      appSubtitle: '上传目录，我们帮您准备可发布的商品卡',
      navMiniApp: '上传',
      navAdmin: '管理',
      miniAppHeading: '上传目录',
      miniAppDescription: '上传目录文件，可选填写说明，随后核对生成的商品卡。',
      adminHeading: '运营面板',
      adminDescription: '查看处理状态、问题，并重试失败步骤。',
      supportedFormatsLabel: '支持的格式',
      limitsLabel: '限制',
      limitsSummary:
        '单文件 ≤ {{maxFileSize}} MiB · 单次 ≤ {{maxTaskSize}} GiB · ≤ {{maxFiles}} 个文件 · PDF ≤ {{maxPdfPages}} 页',
      uploadFilesLabel: '目录文件',
      uploadFilesPlaceholder: '选择一个或多个文件',
      uploadFilesAddMore: '继续添加文件',
      uploadFilesClear: '清空列表',
      uploadFileRemoveAria: '移除文件 {{name}}',
      taskInstructionsLabel: '处理说明',
      taskInstructionsPlaceholder: '例如：重点品牌、需跳过的内容、命名偏好',
      uploadSubmit: '发送文件',
      uploadSelectFiles: '请至少选择一个文件',
      uploadSuccess: '完成：已发送 {{count}} 个文件。请查看下方状态。',
      uploadFailed: '发送文件失败',
      localeLabel: '语言',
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
