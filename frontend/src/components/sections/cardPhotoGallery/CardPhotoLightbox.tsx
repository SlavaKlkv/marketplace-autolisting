import { createPortal } from 'react-dom';
import type { ReactNode, RefObject, TouchEvent } from 'react';
import { ActionIcon, Badge, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { CardMedia } from '../../../api/client';

interface CardPhotoLightboxProps {
  open: boolean;
  orderedMedia: CardMedia[];
  activeMedia: CardMedia;
  canShowPreviewImage: boolean;
  lightboxRef: RefObject<HTMLDivElement>;
  lightboxCloseRef: RefObject<HTMLButtonElement>;
  onClose: () => void;
  onSelectOffset: (delta: number) => void;
  onMarkFailed: (id: string) => void;
  swipeHandlers: {
    onTouchStart: (event: TouchEvent<HTMLDivElement>) => void;
    onTouchEnd: (event: TouchEvent<HTMLDivElement>) => void;
  };
  renderThumbButton: (item: CardMedia, idx: number, keyPrefix?: string) => ReactNode;
}

export function CardPhotoLightbox({
  open,
  orderedMedia,
  activeMedia,
  canShowPreviewImage,
  lightboxRef,
  lightboxCloseRef,
  onClose,
  onSelectOffset,
  onMarkFailed,
  swipeHandlers,
  renderThumbButton,
}: CardPhotoLightboxProps) {
  const { t } = useTranslation();

  if (!open) {
    return null;
  }

  return createPortal(
    <div
      ref={lightboxRef}
      className="mp-photo-lightbox-root"
      role="dialog"
      aria-modal="true"
      aria-label={t('mediaLightboxAria')}
    >
      <div className="mp-photo-lightbox">
        <ActionIcon
          ref={lightboxCloseRef}
          className="mp-photo-lightbox-close"
          variant="subtle"
          color="gray"
          size="lg"
          aria-label={t('mediaLightboxClose')}
          onClick={onClose}
        >
          ✕
        </ActionIcon>

        {orderedMedia.length > 1 ? (
          <ActionIcon
            className="mp-photo-lightbox-nav mp-photo-lightbox-nav-prev"
            variant="subtle"
            color="gray"
            size="xl"
            aria-label={t('mediaLightboxPrev')}
            onClick={() => onSelectOffset(-1)}
          >
            ‹
          </ActionIcon>
        ) : null}

        <div className="mp-photo-lightbox-stage" {...swipeHandlers}>
          {canShowPreviewImage && activeMedia.content_url ? (
            <img
              className="mp-photo-lightbox-image"
              src={activeMedia.content_url}
              alt={activeMedia.storage_key}
              onError={() => onMarkFailed(activeMedia.id)}
              draggable={false}
            />
          ) : (
            <Text size="sm" c="dimmed">
              {activeMedia.storage_key}
            </Text>
          )}
          {activeMedia.is_primary ? (
            <Badge size="sm" variant="filled" className="mp-photo-primary-badge">
              {t('mediaPrimary')}
            </Badge>
          ) : null}
        </div>

        {orderedMedia.length > 1 ? (
          <ActionIcon
            className="mp-photo-lightbox-nav mp-photo-lightbox-nav-next"
            variant="subtle"
            color="gray"
            size="xl"
            aria-label={t('mediaLightboxNext')}
            onClick={() => onSelectOffset(1)}
          >
            ›
          </ActionIcon>
        ) : null}

        <div className="mp-photo-lightbox-thumbs" role="list">
          {orderedMedia.map((item, idx) => renderThumbButton(item, idx, 'lightbox-'))}
        </div>
      </div>
    </div>,
    document.body,
  );
}
