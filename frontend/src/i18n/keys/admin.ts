/** Ключи административной панели оператора. */
import type { LocaleDictionary } from '../types';

export const adminKeys = {
  adminJobErrorSummary: {
    ru: 'Ошибка обработки загрузки. Откройте детали задачи.',
    en: 'Upload processing failed. Open the job details.',
    'zh-CN': '上传处理失败，请打开任务详情。',
  },
  adminUploadTimedOut: {
    ru: 'Загрузка не завершена в отведённое время.',
    en: 'The upload was not completed in time.',
    'zh-CN': '上传未能在规定时间内完成。',
  },
  adminLoadJobs: {
    ru: 'Показать загрузки',
    en: 'Show uploads',
    'zh-CN': '显示上传',
  },
  adminRefreshJobs: {
    ru: 'Обновить',
    en: 'Refresh',
    'zh-CN': '刷新',
  },
  adminFilterWorkflowStatus: {
    ru: 'Статус',
    en: 'Status',
    'zh-CN': '状态',
  },
  adminFilterProcessingOutcome: {
    ru: 'Результат обработки',
    en: 'Processing outcome',
    'zh-CN': '处理结果',
  },
  adminFilterAll: {
    ru: 'Все',
    en: 'All',
    'zh-CN': '全部',
  },
  adminFilterGroupProcessing: {
    ru: 'В работе',
    en: 'In progress',
    'zh-CN': '进行中',
  },
  adminFilterGroupWaiting: {
    ru: 'Ждут решения',
    en: 'Waiting for you',
    'zh-CN': '等待处理',
  },
  adminFilterGroupFinished: {
    ru: 'Завершённые',
    en: 'Finished',
    'zh-CN': '已完成',
  },
  adminSortByLabel: {
    ru: 'Сортировка',
    en: 'Sort by',
    'zh-CN': '排序',
  },
  adminSortCreatedAt: {
    ru: 'Дата создания',
    en: 'Created at',
    'zh-CN': '创建时间',
  },
  adminSortUpdatedAt: {
    ru: 'Дата обновления',
    en: 'Updated at',
    'zh-CN': '更新时间',
  },
  adminSortArchivedAt: {
    ru: 'Дата архивации',
    en: 'Archived at',
    'zh-CN': '归档时间',
  },
  adminSortWorkflowStatus: {
    ru: 'Статус',
    en: 'Status',
    'zh-CN': '状态',
  },
  adminSortProcessingOutcome: {
    ru: 'Результат',
    en: 'Outcome',
    'zh-CN': '结果',
  },
  adminSortOrderAsc: {
    ru: 'По возрастанию',
    en: 'Ascending',
    'zh-CN': '升序',
  },
  adminSortOrderDesc: {
    ru: 'По убыванию',
    en: 'Descending',
    'zh-CN': '降序',
  },
  adminShowArchived: {
    ru: 'Показывать архив',
    en: 'Show archived',
    'zh-CN': '显示归档',
  },
  adminArchivedBadge: {
    ru: 'Архив',
    en: 'Archived',
    'zh-CN': '已归档',
  },
  adminArchivedHint: {
    ru: 'Загрузка в архиве: просмотр доступен, действия — после разархивирования.',
    en: 'This upload is archived: viewing is available, actions require restoring it first.',
    'zh-CN': '该上传已归档：可查看，操作前请先恢复。',
  },
  adminRestoreJob: {
    ru: 'Разархивировать',
    en: 'Restore',
    'zh-CN': '恢复',
  },
  adminJobRestored: {
    ru: 'Загрузка возвращена из архива',
    en: 'Upload restored from archive',
    'zh-CN': '已从归档恢复',
  },
  adminJobsLoading: {
    ru: 'Загрузка списка…',
    en: 'Loading uploads…',
    'zh-CN': '正在加载…',
  },
  adminOutcomeInProgress: {
    ru: 'В процессе',
    en: 'In progress',
    'zh-CN': '进行中',
  },
  adminOutcomeCompleted: {
    ru: 'Завершено',
    en: 'Completed',
    'zh-CN': '已完成',
  },
  adminOutcomeCompletedWithErrors: {
    ru: 'Завершено с ошибками',
    en: 'Completed with errors',
    'zh-CN': '已完成但有错误',
  },
  adminOutcomeFailed: {
    ru: 'Ошибка',
    en: 'Failed',
    'zh-CN': '失败',
  },
  adminOutcomeCancelled: {
    ru: 'Отменено',
    en: 'Cancelled',
    'zh-CN': '已取消',
  },
  adminJobsHeading: {
    ru: 'Загрузки',
    en: 'Uploads',
    'zh-CN': '上传列表',
  },
  adminJobsEmpty: {
    ru: 'Загрузок пока нет',
    en: 'No uploads yet',
    'zh-CN': '暂无上传',
  },
  adminOpenJob: {
    ru: 'Открыть',
    en: 'Open',
    'zh-CN': '打开',
  },
  adminCollapseJob: {
    ru: 'Свернуть',
    en: 'Collapse',
    'zh-CN': '收起',
  },
  adminBackToJobs: {
    ru: 'Назад к загрузкам',
    en: 'Back to uploads',
    'zh-CN': '返回上传列表',
  },
  adminCopyJobId: {
    ru: 'Скопировать ID загрузки',
    en: 'Copy upload ID',
    'zh-CN': '复制上传 ID',
  },
  adminJobIdCopied: {
    ru: 'Скопировано',
    en: 'Copied',
    'zh-CN': '已复制',
  },
  adminJobDetailHeading: {
    ru: 'Детали загрузки',
    en: 'Upload details',
    'zh-CN': '上传详情',
  },
  adminTabOverview: {
    ru: 'Обзор',
    en: 'Overview',
    'zh-CN': '概览',
  },
  adminTabPipeline: {
    ru: 'Пайплайн',
    en: 'Pipeline',
    'zh-CN': '流水线',
  },
  adminTabExtracted: {
    ru: 'Данные',
    en: 'Data',
    'zh-CN': '数据',
  },
  adminTabDocument: {
    ru: 'Документ',
    en: 'Document',
    'zh-CN': '文档',
  },
  adminTabsScrollLeft: {
    ru: 'Прокрутить вкладки влево',
    en: 'Scroll tabs left',
    'zh-CN': '向左滚动标签',
  },
  adminTabsScrollRight: {
    ru: 'Прокрутить вкладки вправо',
    en: 'Scroll tabs right',
    'zh-CN': '向右滚动标签',
  },
  adminRestartFailed: {
    ru: 'Повторить неуспешные',
    en: 'Retry not completed',
    'zh-CN': '重试未通过项',
  },
  adminOpenInWizard: {
    ru: 'Открыть в мастере',
    en: 'Open in wizard',
    'zh-CN': '在向导中打开',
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
    ru: 'ID загрузки',
    en: 'Upload ID',
    'zh-CN': '上传 ID',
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
  adminStagesEmpty: {
    ru: 'Шагов пока нет',
    en: 'No steps yet',
    'zh-CN': '暂无处理步骤',
  },
  adminEvidenceEmpty: {
    ru: 'Источников пока нет',
    en: 'No field sources yet',
    'zh-CN': '暂无字段来源',
  },
  adminAttemptLabel: {
    ru: 'Попытка {{count}}',
    en: 'Attempt {{count}}',
    'zh-CN': '第 {{count}} 次',
  },
  adminAiCallsLabel: {
    ru: 'AI-вызовов: {{count}}',
    en: 'AI calls: {{count}}',
    'zh-CN': 'AI 调用：{{count}}',
  },
  adminAiModelsHeading: {
    ru: 'Модели ИИ',
    en: 'AI models',
    'zh-CN': 'AI 模型',
  },
  adminAiModelsEmpty: {
    ru: 'Вызовов ИИ не было',
    en: 'No AI calls',
    'zh-CN': '暂无 AI 调用',
  },
  adminAiModelCalls: {
    ru: '{{count}} вызов.',
    en: '{{count}} calls',
    'zh-CN': '{{count}} 次调用',
  },
  adminAiModelTokens: {
    ru: '{{input}} / {{output}} ток.',
    en: '{{input}} / {{output}} tok.',
    'zh-CN': '{{input}} / {{output}} tokens',
  },
  adminScopeConfirmed: {
    ru: 'Подтверждена',
    en: 'Confirmed',
    'zh-CN': '已确认',
  },
  adminScopeUnconfirmed: {
    ru: 'Не подтверждена',
    en: 'Unconfirmed',
    'zh-CN': '未确认',
  },
  adminActorLabel: {
    ru: 'Оператор (опционально)',
    en: 'Actor (optional)',
    'zh-CN': '操作人（可选）',
  },
  adminActorPlaceholder: {
    ru: 'Имя или ID оператора',
    en: 'Operator name or ID',
    'zh-CN': '操作员姓名或 ID',
  },
  adminPagesHeading: {
    ru: 'Страницы',
    en: 'Pages',
    'zh-CN': '页面',
  },
  adminPagesEmpty: {
    ru: 'Страниц пока нет',
    en: 'No pages yet',
    'zh-CN': '暂无页面',
  },
  adminBlocksHeading: {
    ru: 'Блоки',
    en: 'Blocks',
    'zh-CN': '内容块',
  },
  adminBlocksEmpty: {
    ru: 'Блоков пока нет',
    en: 'No blocks yet',
    'zh-CN': '暂无内容块',
  },
  adminQualityCoverageHeading: {
    ru: 'Покрытие качества',
    en: 'Quality coverage',
    'zh-CN': '质量覆盖率',
  },
  adminQualityEmpty: {
    ru: 'Данных по качеству пока нет',
    en: 'No quality metrics yet',
    'zh-CN': '暂无质量指标',
  },
  adminQualityPages: {
    ru: 'Страницы: {{completed}}/{{total}}',
    en: 'Pages: {{completed}}/{{total}}',
    'zh-CN': '页面：{{completed}}/{{total}}',
  },
  adminQualityEvidence: {
    ru: 'Подтв. факты: {{confirmed}}/{{total}}',
    en: 'Confirmed evidence: {{confirmed}}/{{total}}',
    'zh-CN': '已确认证据：{{confirmed}}/{{total}}',
  },
  adminQualityPrices: {
    ru: 'Цены со скоупом: {{confirmed}}/{{total}}',
    en: 'Scoped prices: {{confirmed}}/{{total}}',
    'zh-CN': '已确认价格范围：{{confirmed}}/{{total}}',
  },
  adminQualityCardsComplete: {
    ru: 'Заполнено карточек: {{complete}}/{{total}}',
    en: 'Complete cards: {{complete}}/{{total}}',
    'zh-CN': '完整商品卡：{{complete}}/{{total}}',
  },
  adminQualityCardsBreakdown: {
    ru: 'Карточки — одобр.: {{approved}}, откл.: {{rejected}}, на проверке: {{pending}}',
    en: 'Cards — approved: {{approved}}, rejected: {{rejected}}, pending: {{pending}}',
    'zh-CN': '商品卡 — 已批准：{{approved}}，已拒绝：{{rejected}}，待核对：{{pending}}',
  },
  adminQualityConflictsHeading: {
    ru: 'Конфликты и открытые проверки',
    en: 'Conflicts & open reviews',
    'zh-CN': '冲突与待处理项',
  },
  adminQualityOpenMatches: {
    ru: 'Матчи: {{count}}',
    en: 'Matches: {{count}}',
    'zh-CN': '匹配项：{{count}}',
  },
  adminQualityRejectedEvidence: {
    ru: 'Откл. факты: {{count}}',
    en: 'Rejected evidence: {{count}}',
    'zh-CN': '已拒证据：{{count}}',
  },
  adminQualityUnconfirmedPrices: {
    ru: 'Цены без скоупа: {{count}}',
    en: 'Unscoped prices: {{count}}',
    'zh-CN': '未确认价格：{{count}}',
  },
  adminQualityOpenReviews: {
    ru: 'Проверки полей: {{count}}',
    en: 'Field reviews: {{count}}',
    'zh-CN': '字段核对：{{count}}',
  },
  adminQualityOpenClarifications: {
    ru: 'Уточнения: {{count}}',
    en: 'Clarifications: {{count}}',
    'zh-CN': '待确认问题：{{count}}',
  },
  adminDiagnosticsHeading: {
    ru: 'Диагностика системы',
    en: 'System diagnostics',
    'zh-CN': '系统诊断',
  },
  adminDiagnosticsDescription: {
    ru: 'Состояние подключённых сервисов без раскрытия секретов',
    en: 'Status of connected services without exposing secrets',
    'zh-CN': '已连接服务的状态（不暴露敏感信息）',
  },
  adminDiagnosticsCheck: {
    ru: 'Проверить',
    en: 'Check',
    'zh-CN': '检查',
  },
  adminDiagnosticsRefresh: {
    ru: 'Обновить',
    en: 'Refresh',
    'zh-CN': '刷新',
  },
  adminDiagnosticsError: {
    ru: 'Не удалось получить статус сервисов. Попробуйте позже.',
    en: 'Could not load service status. Please try again later.',
    'zh-CN': '无法获取服务状态，请稍后再试。',
  },
} satisfies LocaleDictionary;
