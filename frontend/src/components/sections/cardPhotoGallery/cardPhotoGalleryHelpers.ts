import type { CardMedia } from '../../../api/client';

export const PHOTO_FORMATS = ['JPEG', 'PNG', 'WEBP', 'TIFF'] as const;

export function isSupportedPhoto(file: File): boolean {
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
export function orderMedia(media: CardMedia[]): CardMedia[] {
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

export function resolveDefaultMediaId(media: CardMedia[]): string | null {
  if (media.length === 0) {
    return null;
  }
  const ordered = orderMedia(media);
  const primary = ordered.find((item) => item.is_primary && !item.is_excluded);
  return (primary ?? ordered[0]).id;
}
