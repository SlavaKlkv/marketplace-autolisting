/** Соответствие расширений и MIME поддерживаемым форматам загрузки каталога. */

const FORMAT_MIME: Record<string, string> = {
  PDF: 'application/pdf',
  DOCX: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  PPTX: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
  JPEG: 'image/jpeg',
  PNG: 'image/png',
  TIFF: 'image/tiff',
  WEBP: 'image/webp',
  TXT: 'text/plain',
  CSV: 'text/csv',
  XLSX: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
};

const EXTENSION_TO_FORMAT: Record<string, string> = {
  pdf: 'PDF',
  docx: 'DOCX',
  pptx: 'PPTX',
  jpg: 'JPEG',
  jpeg: 'JPEG',
  png: 'PNG',
  tif: 'TIFF',
  tiff: 'TIFF',
  webp: 'WEBP',
  txt: 'TXT',
  csv: 'CSV',
  xlsx: 'XLSX',
};

/** Нормализует код формата из расширения имени файла (JPG→JPEG, TIF→TIFF). */
export function formatFromFilename(name: string): string | null {
  const parts = name.split('.');
  if (parts.length < 2) {
    return null;
  }
  const ext = parts[parts.length - 1].toLowerCase();
  return EXTENSION_TO_FORMAT[ext] ?? null;
}

export function isSupportedSourceFormat(file: File, formats: string[]): boolean {
  const format = formatFromFilename(file.name);
  return format !== null && formats.includes(format);
}

/** MIME для pre-signed upload: тип браузера или канонический по расширению. */
export function resolveSourceContentType(file: File): string {
  const fromBrowser = (file.type || '').trim().toLowerCase();
  if (fromBrowser && fromBrowser !== 'application/octet-stream') {
    return fromBrowser;
  }
  const format = formatFromFilename(file.name);
  if (format && FORMAT_MIME[format]) {
    return FORMAT_MIME[format];
  }
  return fromBrowser || 'application/octet-stream';
}

/** Значение `accept` для file input — как `accept` у фото-галереи. */
export function sourceFormatsAcceptAttribute(formats: string[]): string {
  const tokens = new Set<string>();
  for (const raw of formats) {
    const format =
      raw.toUpperCase() === 'JPG'
        ? 'JPEG'
        : raw.toUpperCase() === 'TIF'
          ? 'TIFF'
          : raw.toUpperCase();
    const mime = FORMAT_MIME[format];
    if (!mime) {
      continue;
    }
    tokens.add(mime);
    if (format === 'JPEG') {
      tokens.add('.jpg');
      tokens.add('.jpeg');
    } else if (format === 'TIFF') {
      tokens.add('.tif');
      tokens.add('.tiff');
    } else {
      tokens.add(`.${format.toLowerCase()}`);
    }
  }
  return Array.from(tokens).join(',');
}
