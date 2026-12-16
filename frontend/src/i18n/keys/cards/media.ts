/** Card i18n keys — media domain. */
import type { LocaleDictionary } from '../../types';

export const cardMediaKeys = {
  mediaNoPhoto: {
    ru: 'Фото не прикреплены',
    en: 'No photos attached',
    'zh-CN': '暂无图片',
  },
  mediaHeading: {
    ru: 'Фотографии товара',
    en: 'Product photos',
    'zh-CN': '商品图片',
  },
  mediaEmpty: {
    ru: 'Фотографии ещё не прикреплены',
    en: 'No photos attached yet',
    'zh-CN': '暂无图片',
  },
  mediaPrimary: {
    ru: 'главное фото',
    en: 'main photo',
    'zh-CN': '主图',
  },
  mediaExcluded: {
    ru: 'скрыто',
    en: 'hidden',
    'zh-CN': '已隐藏',
  },
  mediaTapToAdd: {
    ru: 'Нажмите, чтобы выбрать фото',
    en: 'Tap to choose photos',
    'zh-CN': '点击选择照片',
  },
  mediaTapHint: {
    ru: 'Можно выбрать одно или несколько фото (JPEG, PNG, WEBP, TIFF). Карточка — 3:4',
    en: 'Select one or multiple photos (JPEG, PNG, WEBP, TIFF). Frame ratio — 3:4',
    'zh-CN': '可选择一张或多张照片（JPEG、PNG、WEBP、TIFF）。卡片比例 3:4',
  },
  mediaAddMore: {
    ru: 'Добавить фото',
    en: 'Add photos',
    'zh-CN': '添加照片',
  },
  mediaUploading: {
    ru: 'Загружаем фото {{current}} из {{total}}…',
    en: 'Uploading photo {{current}} of {{total}}…',
    'zh-CN': '正在上传第 {{current}} / {{total}} 张照片…',
  },
  mediaUploaded: {
    ru: 'Фотографии добавлены',
    en: 'Photos added',
    'zh-CN': '照片已添加',
  },
  mediaSetPrimary: {
    ru: 'Сделать главным',
    en: 'Set as main',
    'zh-CN': '设为主图',
  },
  mediaOrganizeHeading: {
    ru: 'Разложить фото и товары',
    en: 'Organize photos and products',
    'zh-CN': '整理照片和商品',
  },
  mediaTargetCard: {
    ru: 'Другая карточка',
    en: 'Target card',
    'zh-CN': '目标商品卡',
  },
  mediaToMove: {
    ru: 'Фото для переноса',
    en: 'Photo to move',
    'zh-CN': '要移动的照片',
  },
  mediaMove: {
    ru: 'Перенести фото',
    en: 'Move photo',
    'zh-CN': '移动照片',
  },
  mediaDelete: {
    ru: 'Удалить',
    en: 'Delete',
    'zh-CN': '删除',
  },
  mediaDeleted: {
    ru: 'Фото удалено',
    en: 'Photo deleted',
    'zh-CN': '照片已删除',
  },
  mediaPrimaryUpdated: {
    ru: 'Главное фото обновлено',
    en: 'Main photo updated',
    'zh-CN': '主图已更新',
  },
  mediaGalleryAria: {
    ru: 'Выбрать фотографии товара',
    en: 'Choose product photos',
    'zh-CN': '选择商品照片',
  },
  mediaOpenLightbox: {
    ru: 'Открыть увеличенный просмотр',
    en: 'Open enlarged photo view',
    'zh-CN': '打开大图预览',
  },
  mediaLightboxAria: {
    ru: 'Увеличенный просмотр фотографий',
    en: 'Enlarged photo gallery',
    'zh-CN': '大图相册',
  },
  mediaLightboxClose: {
    ru: 'Закрыть просмотр',
    en: 'Close gallery',
    'zh-CN': '关闭预览',
  },
  mediaLightboxPrev: {
    ru: 'Предыдущее фото',
    en: 'Previous photo',
    'zh-CN': '上一张',
  },
  mediaLightboxNext: {
    ru: 'Следующее фото',
    en: 'Next photo',
    'zh-CN': '下一张',
  },
} satisfies LocaleDictionary;
