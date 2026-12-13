/** Ключи административной панели оператора. */
import type { LocaleDictionary } from '../types';

export const adminKeys = {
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
  adminCollapseJob: {
    ru: 'Свернуть',
    en: 'Collapse',
    'zh-CN': '收起',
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
} satisfies LocaleDictionary;
