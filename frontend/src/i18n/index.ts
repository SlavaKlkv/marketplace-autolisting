/** Ресурсы локализации интерфейса (`ui_locale`: ru, en, zh-CN), независимые от языка карточек. */
import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';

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
      apiOnline: 'API подключён',
      apiOffline: 'Автономный предпросмотр (API не запущен)',
      localeLabel: 'Язык интерфейса',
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
      apiOnline: 'API connected',
      apiOffline: 'Standalone preview (API offline)',
      localeLabel: 'Interface language',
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
      apiOnline: 'API 已连接',
      apiOffline: '离线预览（API 未运行）',
      localeLabel: '界面语言',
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
