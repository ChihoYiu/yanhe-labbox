import { useRef, useState, type DragEvent } from 'react';
import { FileText, Upload, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

export interface FileDropzoneProps {
  accept: string;
  file: File | null;
  onSelect: (file: File | null) => void;
  disabled?: boolean;
  title?: string;
  hint?: string;
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function FileDropzone({
  accept,
  file,
  onSelect,
  disabled = false,
  title = '把文件拖到这里，或点击选择',
  hint = '支持 CSV，单个文件不超过 10 MB。',
}: FileDropzoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  function openPicker() {
    if (!disabled) inputRef.current?.click();
  }

  function handleDragOver(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    if (!disabled) setDragging(true);
  }

  function handleDragLeave(event: DragEvent<HTMLDivElement>) {
    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
      setDragging(false);
    }
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    if (disabled) return;
    const next = event.dataTransfer.files[0];
    if (next) onSelect(next);
  }

  return (
    <div>
      {file ? (
        <div className="rounded-md border border-border bg-bg px-3.5 py-3">
          <div className="flex items-center gap-3">
            <FileText className="h-5 w-5 shrink-0 text-ink-muted" aria-hidden />
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm text-ink" title={file.name}>
                {file.name}
              </p>
              <p className="mt-0.5 text-xs text-ink-muted nums">{formatSize(file.size)}</p>
            </div>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="h-7 w-7 shrink-0"
              aria-label="移除已选文件"
              disabled={disabled}
              onClick={() => onSelect(null)}
            >
              <X className="h-3.5 w-3.5" aria-hidden />
            </Button>
          </div>
        </div>
      ) : (
        <div
          role="button"
          tabIndex={0}
          aria-label="选择或拖入 CSV 文件"
          aria-disabled={disabled || undefined}
          onClick={openPicker}
          onKeyDown={(event) => {
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault();
              openPicker();
            }
          }}
          onDragEnter={handleDragOver}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
          className={cn(
            'flex cursor-pointer flex-col items-center rounded-lg border border-dashed px-6 py-8 text-center transition-colors duration-fast ease-standard',
            'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring',
            dragging
              ? 'border-accent bg-accent-soft'
              : 'border-border hover:border-ink-muted hover:bg-bg',
            disabled && 'pointer-events-none opacity-60',
          )}
        >
          <Upload
            className={cn(
              'h-6 w-6 transition-colors duration-fast ease-standard',
              dragging ? 'text-accent' : 'text-ink-muted',
            )}
            strokeWidth={1.5}
            aria-hidden
          />
          <p className="mt-3 text-sm text-ink">{title}</p>
          <p className="mt-1 text-xs leading-relaxed text-ink-muted">{hint}</p>
        </div>
      )}
      <input
        ref={inputRef}
        type="file"
        accept={accept}
        aria-label="选择文件"
        className="sr-only"
        onChange={(event) => {
          const next = event.target.files?.[0];
          event.target.value = '';
          if (next) onSelect(next);
        }}
      />
    </div>
  );
}
