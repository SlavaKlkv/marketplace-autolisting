import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type KeyboardEvent,
} from 'react';
import { Badge, Button, Group, Loader, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { CardMedia } from '../../api/client';

function resolveDefaultMediaId(media: CardMedia[]): string | null {
  if (media.length === 0) {
    return null;
  }
  const primary = media.find((item) => item.is_primary && !item.is_excluded);
  return (primary ?? media[0]).id;
}

export interface CardPhotoGalleryProps {
  cardId: string;
  media: CardMedia[];
  busy: boolean;
  uploadProgress: { current: number; total: number } | null;
  onUploadFiles: (files: File[]) => void;
  onSetPrimary: (mediaId: string) => void;
  onDeleteMedia: (mediaId: string) => void;
}

/** Интерактивная фото-зона карточки: выбор одного или нескольких фото по тапу и управление галереей. */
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
  const prevMediaCountRef = useRef(media.length);
  const prevCardIdRef = useRef(cardId);
  const [dragging, setDragging] = useState(false);
  const [failedIds, setFailedIds] = useState<Record<string, boolean>>({});
  const [selectedMediaId, setSelectedMediaId] = useState<string | null>(() =>
    resolveDefaultMediaId(media),
  );

  useEffect(() => {
    if (prevCardIdRef.current !== cardId) {
      prevCardIdRef.current = cardId;
      prevMediaCountRef.current = media.length;
      setFailedIds({});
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

  const activeMedia = media.find((item) => item.id === selectedMediaId) ?? media[0] ?? null;

  const openPicker = () => {
    if (!busy) {
      fileInputRef.current?.click();
    }
  };

  const handleInputChange = (event: ChangeEvent<HTMLInputElement>) => {
    const selected = Array.from(event.currentTarget.files ?? []);
    event.currentTarget.value = '';
    if (selected.length > 0) {
      onUploadFiles(selected);
    }
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    if (busy) {
      return;
    }
    const dropped = Array.from(event.dataTransfer.files ?? []);
    if (dropped.length > 0) {
      onUploadFiles(dropped);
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

  const handleZoneKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      openPicker();
    }
  };

  const markFailed = (id: string) => {
    setFailedIds((current) => (current[id] ? current : { ...current, [id]: true }));
  };

  const canShowPreviewImage = Boolean(activeMedia?.content_url && !failedIds[activeMedia.id]);

  return (
    <Stack gap="xs" className="mp-card-photo-col">
      <input
        ref={fileInputRef}
        type="file"
        accept="image/jpeg,image/png,image/webp,image/tiff"
        multiple
        disabled={busy}
        aria-label={t('mediaGalleryAria')}
        onChange={handleInputChange}
        style={{ display: 'none' }}
      />

      <div
        className="mp-photo-zone"
        role="button"
        tabIndex={busy ? -1 : 0}
        aria-disabled={busy ? 'true' : undefined}
        aria-label={t('mediaGalleryAria')}
        data-dragging={dragging ? 'true' : 'false'}
        data-has-media={activeMedia ? 'true' : 'false'}
        onClick={openPicker}
        onKeyDown={handleZoneKeyDown}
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
        ) : activeMedia ? (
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

            <Group gap="xs" justify="center" wrap="wrap">
              {activeMedia.is_primary ? (
                <Badge size="xs" variant="light">
                  {t('mediaPrimary')}
                </Badge>
              ) : null}
              {activeMedia.is_excluded ? (
                <Badge size="xs" color="gray" variant="light">
                  {t('mediaExcluded')}
                </Badge>
              ) : null}
              <span className="mp-photo-overlay">+ {t('mediaAddMore')}</span>
            </Group>
          </>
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

      {media.length > 0 ? (
        <>
          <div className="mp-photo-thumbs">
            {media.map((item, idx) => {
              const isActive = activeMedia?.id === item.id;
              const showThumbImg = Boolean(item.content_url && !failedIds[item.id]);
              return (
                <button
                  key={item.id}
                  type="button"
                  className="mp-photo-thumb"
                  data-active={isActive ? 'true' : 'false'}
                  aria-label={`${t('mediaHeading')} #${idx + 1}`}
                  onClick={() => setSelectedMediaId(item.id)}
                >
                  {showThumbImg && item.content_url ? (
                    <img
                      src={item.content_url}
                      alt={`${item.storage_key} #${idx + 1}`}
                      onError={() => markFailed(item.id)}
                    />
                  ) : (
                    <span>
                      #{idx + 1}
                      {item.is_primary ? ' ★' : ''}
                    </span>
                  )}
                </button>
              );
            })}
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
    </Stack>
  );
}
