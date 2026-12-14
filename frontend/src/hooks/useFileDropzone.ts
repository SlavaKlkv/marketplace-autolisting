import {
  useCallback,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type KeyboardEvent,
} from 'react';

interface UseFileDropzoneOptions {
  busy: boolean;
  onFiles: (files: File[]) => void;
}

/** Hidden file input, drag-and-drop zone state, and keyboard activation for file pickers. */
export function useFileDropzone({ busy, onFiles }: UseFileDropzoneOptions) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);

  const openPicker = useCallback(() => {
    if (!busy) {
      fileInputRef.current?.click();
    }
  }, [busy]);

  const handleInputChange = useCallback(
    (event: ChangeEvent<HTMLInputElement>) => {
      const selected = Array.from(event.currentTarget.files ?? []);
      event.currentTarget.value = '';
      if (selected.length > 0) {
        onFiles(selected);
      }
    },
    [onFiles],
  );

  const handleDrop = useCallback(
    (event: DragEvent<HTMLDivElement>) => {
      event.preventDefault();
      setDragging(false);
      if (busy) {
        return;
      }
      const dropped = Array.from(event.dataTransfer.files ?? []);
      if (dropped.length > 0) {
        onFiles(dropped);
      }
    },
    [busy, onFiles],
  );

  const handleDragOver = useCallback(
    (event: DragEvent<HTMLDivElement>) => {
      event.preventDefault();
      if (!busy) {
        setDragging(true);
      }
    },
    [busy],
  );

  const handleDragLeave = useCallback((event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
  }, []);

  const handleActivatorKeyDown = useCallback(
    (event: KeyboardEvent<HTMLDivElement>) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        openPicker();
      }
    },
    [openPicker],
  );

  return {
    fileInputRef,
    dragging,
    openPicker,
    handleInputChange,
    handleDrop,
    handleDragOver,
    handleDragLeave,
    handleActivatorKeyDown,
  };
}
