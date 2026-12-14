import { renderHook } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { useFileDropzone } from './useFileDropzone';

describe('useFileDropzone', () => {
  it('does not open picker while busy', () => {
    const onFiles = vi.fn();
    const { result } = renderHook(() => useFileDropzone({ busy: true, onFiles }));

    const click = vi.fn();
    result.current.fileInputRef.current = { click } as unknown as HTMLInputElement;
    result.current.openPicker();

    expect(click).not.toHaveBeenCalled();
  });

  it('opens picker when not busy', () => {
    const onFiles = vi.fn();
    const { result } = renderHook(() => useFileDropzone({ busy: false, onFiles }));

    const click = vi.fn();
    result.current.fileInputRef.current = { click } as unknown as HTMLInputElement;
    result.current.openPicker();

    expect(click).toHaveBeenCalledOnce();
  });
});
