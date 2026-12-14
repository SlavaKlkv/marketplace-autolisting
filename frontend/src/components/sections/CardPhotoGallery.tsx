import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type KeyboardEvent,
  type TouchEvent,
} from 'react';
import { createPortal } from 'react-dom';
import { ActionIcon, Badge, Button, Group, Loader, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { CardMedia } from '../../api/client';
import { StatusBanner } from '../StatusBanner';

const PHOTO_FORMATS = ['JPEG', 'PNG', 'WEBP', 'TIFF'] as const;

function isSupportedPhoto(file: File): boolean {
  const parts = file.name.split('.');
  const ext = parts.length > 1 ? parts[parts.length - 1].toUpperCase() : '';
  const format = ext === 'JPG' ? 'JPEG' : ext === 'TIF' ? 'TIFF' : ext;
  if ((PHOTO_FORMATS as readonly string[]).includes(format)) {
    return true;
  }
  const mime = (file.type || '').toLowerCase();
  return (
    mime === 'image/jpeg' || mime === 'image/png' || mime === 'image/webp' || mime === 'image/tiff'
  );
}

/** Главное фото всегда первым; относительный порядок остальных сохраняется. */
function orderMedia(media: CardMedia[]): CardMedia[] {
  const primary: CardMedia[] = [];
  const rest: CardMedia[] = [];
  for (const item of media) {
    if (item.is_primary) {
      primary.push(item);
    } else {
      rest.push(item);
    }
  }
  return [...primary, ...rest];
}

function resolveDefaultMediaId(media: CardMedia[]): string | null {
  if (media.length === 0) {
    return null;
  }
  const ordered = orderMedia(media);
  const primary = ordered.find((item) => item.is_primary && !item.is_excluded);
  return (primary ?? ordered[0]).id;
}

interface CardPhotoGalleryProps {
  cardId: string;
  media: CardMedia[];
  busy: boolean;
  uploadProgress: { current: number; total: number } | null;
  onUploadFiles: (files: File[]) => void;
  onSetPrimary: (mediaId: string) => void;
  onDeleteMedia: (mediaId: string) => void;
}

/** Интерактивная фото-зона карточки: предпросмотр, миниатюры и lightbox. */
export function CardPhotoGallery({
  cardId,
  media,
  busy,
  uploadProgress,
  onUploadFiles,
  onSetPrimary,
  onDeleteMedia,
}: CardPhotoGalleryProps) {
  const { t } = useTranslation();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const lightboxRef = useRef<HTMLDivElement | null>(null);
  const lightboxCloseRef = useRef<HTMLButtonElement | null>(null);
  const touchStartXRef = useRef<number | null>(null);
  const prevMediaCountRef = useRef(media.length);
  const prevCardIdRef = useRef(cardId);
  const [dragging, setDragging] = useState(false);
  const [rejectedFiles, setRejectedFiles] = useState<string[]>([]);
  const [failedIds, setFailedIds] = useState<Record<string, boolean>>({});
  const [lightboxOpen, setLightboxOpen] = useState(false);
  const [selectedMediaId, setSelectedMediaId] = useState<string | null>(() =>
    resolveDefaultMediaId(media),
  );

  const orderedMedia = useMemo(() => orderMedia(media), [media]);

  useEffect(() => {
    if (prevCardIdRef.current !== cardId) {
      prevCardIdRef.current = cardId;
      prevMediaCountRef.current = media.length;
      setFailedIds({});
      setLightboxOpen(false);
      setSelectedMediaId(resolveDefaultMediaId(media));
      return;
    }
    if (media.length > prevMediaCountRef.current && media.length > 0) {
      setSelectedMediaId(media[media.length - 1].id);
    } else if (!media.some((item) => item.id === selectedMediaId)) {
      setSelectedMediaId(resolveDefaultMediaId(media));
    }
    prevMediaCountRef.current = media.length;
  }, [cardId, media, selectedMediaId]);

  const activeMedia =
    orderedMedia.find((item) => item.id === selectedMediaId) ?? orderedMedia[0] ?? null;
  const resolvedIndex = activeMedia
    ? orderedMedia.findIndex((item) => item.id === activeMedia.id)
    : -1;

  const selectByOffset = useCallback(
    (delta: number) => {
      if (orderedMedia.length === 0 || resolvedIndex < 0) {
        return;
      }
      const nextIndex = (resolvedIndex + delta + orderedMedia.length) % orderedMedia.length;
      setSelectedMediaId(orderedMedia[nextIndex].id);
    },
    [orderedMedia, resolvedIndex],
  );

  useEffect(() => {
    if (!lightboxOpen) {
      return;
    }
    const previousFocus = document.activeElement;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    lightboxCloseRef.current?.focus();

    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopImmediatePropagation();
        setLightboxOpen(false);
      } else if (event.key === 'Tab') {
        const focusable = lightboxRef.current?.querySelectorAll<HTMLElement>(
          'button:not(:disabled), input:not(:disabled), [href], select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])',
        );
        if (!focusable?.length) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      } else if (event.key === 'ArrowLeft') {
        event.preventDefault();
        selectByOffset(-1);
      } else if (event.key === 'ArrowRight') {
        event.preventDefault();
        selectByOffset(1);
      }
    };
    window.addEventListener('keydown', onKeyDown, true);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener('keydown', onKeyDown, true);
      if (previousFocus instanceof HTMLElement && previousFocus.isConnected) {
        previousFocus.focus();
      }
    };
  }, [lightboxOpen, selectByOffset]);

  const openPicker = () => {
    if (!busy) {
      fileInputRef.current?.click();
    }
  };

  const openLightbox = () => {
    if (activeMedia) {
      setLightboxOpen(true);
    }
  };

  const closeLightbox = () => {
    setLightboxOpen(false);
  };

  const takeSupportedPhotos = (incoming: File[]) => {
    const accepted = incoming.filter(isSupportedPhoto);
    const rejected = incoming.filter((file) => !isSupportedPhoto(file));
    if (rejected.length > 0) {
      setRejectedFiles((current) => [...current, ...rejected.map((file) => file.name)]);
    }
    if (accepted.length > 0) {
      onUploadFiles(accepted);
    }
  };

  const handleInputChange = (event: ChangeEvent<HTMLInputElement>) => {
    const selected = Array.from(event.currentTarget.files ?? []);
    event.currentTarget.value = '';
    if (selected.length > 0) {
      // `accept` фильтрует picker; на всякий случай режем и здесь (как в Mini App).
      takeSupportedPhotos(selected);
    }
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    if (busy) {
      return;
    }
    // Drag-and-drop обходит `accept` — отсекаем не-фото до запроса к API.
    const dropped = Array.from(event.dataTransfer.files ?? []);
    if (dropped.length > 0) {
      takeSupportedPhotos(dropped);
    }
  };

  const handleDragOver = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    if (!busy) {
      setDragging(true);
    }
  };

  const handleDragLeave = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
  };

  const handleEmptyZoneKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      openPicker();
    }
  };

  const handlePreviewKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      openLightbox();
    }
  };

  const handleTouchStart = (event: TouchEvent<HTMLDivElement>) => {
    touchStartXRef.current = event.changedTouches[0]?.clientX ?? null;
  };

  const handleTouchEnd = (event: TouchEvent<HTMLDivElement>) => {
    const startX = touchStartXRef.current;
    touchStartXRef.current = null;
    if (startX == null || orderedMedia.length < 2) {
      return;
    }
    const endX = event.changedTouches[0]?.clientX;
    if (endX == null) {
      return;
    }
    const delta = endX - startX;
    if (Math.abs(delta) < 40) {
      return;
    }
    selectByOffset(delta < 0 ? 1 : -1);
  };

  const markFailed = (id: string) => {
    setFailedIds((current) => (current[id] ? current : { ...current, [id]: true }));
  };

  const canShowPreviewImage = Boolean(activeMedia?.content_url && !failedIds[activeMedia.id]);

  const renderThumbButton = (item: CardMedia, idx: number, keyPrefix = '') => {
    const isActive = activeMedia?.id === item.id;
    const showThumbImg = Boolean(item.content_url && !failedIds[item.id]);
    return (
      <button
        key={`${keyPrefix}${item.id}`}
        type="button"
        className="mp-photo-thumb"
        data-active={isActive ? 'true' : 'false'}
        data-primary={item.is_primary ? 'true' : 'false'}
        aria-label={
          item.is_primary
            ? `${t('mediaHeading')} #${idx + 1}, ${t('mediaPrimary')}`
            : `${t('mediaHeading')} #${idx + 1}`
        }
        aria-current={isActive ? 'true' : undefined}
        onClick={() => setSelectedMediaId(item.id)}
      >
        {showThumbImg && item.content_url ? (
          <img
            src={item.content_url}
            alt={`${item.storage_key} #${idx + 1}`}
            onError={() => markFailed(item.id)}
          />
        ) : (
          <span>#{idx + 1}</span>
        )}
        {item.is_primary ? (
          <span className="mp-photo-thumb-primary" aria-hidden="true">
            ★
          </span>
        ) : null}
      </button>
    );
  };

  const lightbox =
    lightboxOpen && activeMedia
      ? createPortal(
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
                onClick={closeLightbox}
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
                  onClick={() => selectByOffset(-1)}
                >
                  ‹
                </ActionIcon>
              ) : null}

              <div
                className="mp-photo-lightbox-stage"
                onTouchStart={handleTouchStart}
                onTouchEnd={handleTouchEnd}
              >
                {canShowPreviewImage && activeMedia.content_url ? (
                  <img
                    className="mp-photo-lightbox-image"
                    src={activeMedia.content_url}
                    alt={activeMedia.storage_key}
                    onError={() => markFailed(activeMedia.id)}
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
                  onClick={() => selectByOffset(1)}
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
        )
      : null;

  return (
    <Stack gap="xs" className="mp-card-photo-col">
      <input
        ref={fileInputRef}
        type="file"
        accept="image/jpeg,image/png,image/webp,image/tiff,.jpg,.jpeg,.png,.webp,.tif,.tiff"
        multiple
        disabled={busy}
        aria-label={t('mediaGalleryAria')}
        onChange={handleInputChange}
        style={{ display: 'none' }}
      />

      {rejectedFiles.length > 0 ? (
        <StatusBanner
          tone="error"
          title={t('uploadUnsupportedTitle')}
          onDismiss={() => setRejectedFiles([])}
        >
          <Stack gap={2} mah={140} style={{ overflowY: 'auto' }}>
            {rejectedFiles.map((name, index) => (
              <Text key={`${name}-${index}`} size="sm" style={{ overflowWrap: 'anywhere' }}>
                {name}
              </Text>
            ))}
          </Stack>
          <Text size="sm" mt="xs">
            {t('uploadUnsupportedHint')}
          </Text>
        </StatusBanner>
      ) : null}

      {activeMedia ? (
        <div
          className="mp-photo-zone"
          role="button"
          tabIndex={0}
          aria-label={t('mediaOpenLightbox')}
          data-dragging={dragging ? 'true' : 'false'}
          data-has-media="true"
          onClick={openLightbox}
          onKeyDown={handlePreviewKeyDown}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
        >
          {uploadProgress ? (
            <Stack gap="xs" align="center">
              <Loader size="sm" />
              <Text size="xs" c="dimmed">
                {t('mediaUploading', uploadProgress)}
              </Text>
            </Stack>
          ) : (
            <>
              {canShowPreviewImage && activeMedia.content_url ? (
                <img
                  className="mp-photo-preview"
                  src={activeMedia.content_url}
                  alt={activeMedia.storage_key}
                  onError={() => markFailed(activeMedia.id)}
                />
              ) : (
                <Stack gap={4} align="center" py="sm">
                  <Text size="sm" fw={500} style={{ wordBreak: 'break-all' }}>
                    {activeMedia.storage_key}
                  </Text>
                  {activeMedia.width && activeMedia.height ? (
                    <Text size="xs" c="dimmed">
                      {activeMedia.width} × {activeMedia.height}
                      {activeMedia.mime_type ? ` · ${activeMedia.mime_type}` : ''}
                    </Text>
                  ) : activeMedia.mime_type ? (
                    <Text size="xs" c="dimmed">
                      {activeMedia.mime_type}
                    </Text>
                  ) : null}
                </Stack>
              )}

              <div className="mp-photo-zone-badges">
                {activeMedia.is_primary ? (
                  <Badge size="xs" variant="filled" className="mp-photo-primary-badge">
                    {t('mediaPrimary')}
                  </Badge>
                ) : null}
                {activeMedia.is_excluded ? (
                  <Badge size="xs" color="gray" variant="light">
                    {t('mediaExcluded')}
                  </Badge>
                ) : null}
              </div>
            </>
          )}
        </div>
      ) : (
        <div
          className="mp-photo-zone"
          role="button"
          tabIndex={busy ? -1 : 0}
          aria-disabled={busy ? 'true' : undefined}
          aria-label={t('mediaGalleryAria')}
          data-dragging={dragging ? 'true' : 'false'}
          data-has-media="false"
          onClick={openPicker}
          onKeyDown={handleEmptyZoneKeyDown}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
        >
          {uploadProgress ? (
            <Stack gap="xs" align="center">
              <Loader size="sm" />
              <Text size="xs" c="dimmed">
                {t('mediaUploading', uploadProgress)}
              </Text>
            </Stack>
          ) : (
            <>
              <svg width="28" height="28" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <rect
                  x="3"
                  y="5"
                  width="18"
                  height="14"
                  rx="2"
                  stroke="currentColor"
                  strokeWidth="1.6"
                />
                <circle cx="8.5" cy="10" r="1.5" fill="currentColor" />
                <path
                  d="M21 15l-4.5-4.5a1.5 1.5 0 0 0-2.1 0L7 18"
                  stroke="currentColor"
                  strokeWidth="1.6"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
              <Text size="sm" fw={500}>
                {t('mediaTapToAdd')}
              </Text>
              <Text size="xs" c="dimmed">
                {t('mediaTapHint')}
              </Text>
            </>
          )}
        </div>
      )}

      {orderedMedia.length > 0 ? (
        <>
          <div className="mp-photo-thumbs" role="list" aria-label={t('mediaHeading')}>
            {orderedMedia.map((item, idx) => renderThumbButton(item, idx))}
            <button
              type="button"
              className="mp-photo-thumb-add"
              aria-label={t('mediaAddMore')}
              disabled={busy}
              onClick={openPicker}
            >
              +
            </button>
          </div>

          {activeMedia ? (
            <Group gap="xs" wrap="wrap">
              {!activeMedia.is_primary ? (
                <Button
                  size="compact-xs"
                  variant="default"
                  disabled={busy}
                  onClick={() => onSetPrimary(activeMedia.id)}
                >
                  {t('mediaSetPrimary')}
                </Button>
              ) : null}
              <Button
                size="compact-xs"
                variant="subtle"
                color="red"
                disabled={busy}
                onClick={() => onDeleteMedia(activeMedia.id)}
              >
                {t('mediaDelete')}
              </Button>
            </Group>
          ) : null}
        </>
      ) : null}

      {lightbox}
    </Stack>
  );
}
