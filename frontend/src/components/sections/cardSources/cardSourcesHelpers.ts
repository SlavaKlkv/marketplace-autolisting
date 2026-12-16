import type { CardSource } from '../../../api/cards';

export const SOURCES_PER_PAGE = 5;
export const VISIBLE_LOCATIONS_LIMIT = 2;

export interface PreviewTarget {
  title: string;
  url: string;
  downloadUrl: string | null;
  mode: 'image' | 'pdf' | 'structured';
  sheetName: string | null;
  rowNumber: number | null;
}

export interface StructuredTableRow {
  row_number: number;
  cells: string[];
}

export interface StructuredBlock {
  kind: 'paragraph' | 'image';
  text?: string;
  image_index?: number | null;
}

export interface StructuredSection {
  title: string | null;
  paragraphs: string[];
  tables: string[][][];
  blocks?: StructuredBlock[];
}

export interface StructuredPreviewData {
  kind: 'table' | 'text' | 'document' | 'pdf' | 'image';
  filename: string;
  source_format: string;
  download_url: string;
  media_url: string | null;
  sheets: string[];
  active_sheet: string | null;
  headers: string[];
  rows: StructuredTableRow[];
  total_rows: number;
  highlight_row: number | null;
  lines: string[];
  total_lines: number;
  sections: StructuredSection[];
  /** Абсолютные URL картинок документа по `image_index` из `blocks`. */
  images?: string[];
  truncated: boolean;
}

export interface RouteBadgeMeta {
  labelKey: string;
  hintKey: string;
  color: string;
}

export function getRouteBadgeMeta(route: string): RouteBadgeMeta | null {
  const normalized = route.toUpperCase();
  if (normalized === 'DETERMINISTIC') {
    return null;
  }
  if (normalized === 'OCR_LAYOUT') {
    return {
      labelKey: 'extractionRouteOcr',
      hintKey: 'extractionRouteOcrHint',
      color: 'yellow',
    };
  }
  return {
    labelKey: 'extractionRouteLlm',
    hintKey: 'extractionRouteLlmHint',
    color: 'orange',
  };
}

export function isImagePreview(source: CardSource, url: string): boolean {
  if (url.includes('page=')) {
    return true;
  }
  const mime = (source.mime_type ?? '').toLowerCase();
  if (mime.startsWith('image/')) {
    return true;
  }
  const fmt = (source.source_format ?? '').toUpperCase();
  return (
    fmt === 'JPEG' ||
    fmt === 'JPG' ||
    fmt === 'PNG' ||
    fmt === 'WEBP' ||
    fmt === 'TIFF' ||
    fmt === 'GIF'
  );
}

export function isPdfPreview(source: CardSource): boolean {
  const mime = (source.mime_type ?? '').toLowerCase();
  const fmt = (source.source_format ?? '').toUpperCase();
  return fmt === 'PDF' || mime === 'application/pdf';
}

export function extractRowNumber(locator?: string): number | null {
  if (!locator) return null;
  const match = locator.match(/row\s*[=:]\s*(\d+)/i);
  if (!match) return null;
  const parsed = Number.parseInt(match[1], 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
}

export function toDownloadUrl(url: string | null): string | null {
  if (!url) return null;
  const base = url.split('?')[0];
  return `${base}?download=true`;
}

export function toStructuredDataUrl(
  baseUrl: string,
  sheet: string | null,
  row: number | null,
): string {
  const cleanBase = baseUrl.split('?')[0].replace(/\/preview$/, '/preview-data');
  const params = new URLSearchParams();
  if (sheet) params.set('sheet', sheet);
  if (row != null) params.set('row', String(row));
  const qs = params.toString();
  return qs ? `${cleanBase}?${qs}` : cleanBase;
}
