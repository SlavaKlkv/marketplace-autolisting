import { useEffect, useState } from 'react';

import {
  toStructuredDataUrl,
  type PreviewTarget,
  type StructuredPreviewData,
} from './cardSourcesHelpers';

interface UseStructuredSourcePreviewResult {
  previewFailed: boolean;
  previewExpired: boolean;
  structuredLoading: boolean;
  structuredData: StructuredPreviewData | null;
  setPreviewFailed: (failed: boolean) => void;
  setPreviewExpired: (expired: boolean) => void;
}

export function useStructuredSourcePreview(
  preview: PreviewTarget | null,
): UseStructuredSourcePreviewResult {
  const [previewFailed, setPreviewFailed] = useState(false);
  const [previewExpired, setPreviewExpired] = useState(false);
  const [structuredLoading, setStructuredLoading] = useState(false);
  const [structuredData, setStructuredData] = useState<StructuredPreviewData | null>(null);

  useEffect(() => {
    if (!preview || preview.mode !== 'structured') {
      setStructuredData(null);
      setStructuredLoading(false);
      return;
    }

    const controller = new AbortController();
    setStructuredLoading(true);
    setPreviewFailed(false);
    setPreviewExpired(false);

    const dataUrl = toStructuredDataUrl(preview.url, preview.sheetName, preview.rowNumber);
    fetch(dataUrl, { signal: controller.signal })
      .then(async (res) => {
        if (res.status === 410) {
          setPreviewExpired(true);
          setStructuredData(null);
          return;
        }
        if (!res.ok) {
          setPreviewFailed(true);
          setStructuredData(null);
          return;
        }
        const json = (await res.json()) as StructuredPreviewData;
        setStructuredData(json);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        setPreviewFailed(true);
        setStructuredData(null);
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setStructuredLoading(false);
        }
      });

    return () => controller.abort();
  }, [preview]);

  return {
    previewFailed,
    previewExpired,
    structuredLoading,
    structuredData,
    setPreviewFailed,
    setPreviewExpired,
  };
}
