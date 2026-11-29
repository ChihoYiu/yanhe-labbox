import type { Paper } from '@/contracts/domain';
import type { ApiErrorCopy } from '@/lib/api-error-copy';
import { Button } from '@/components/ui/button';

export type PaperImportMode = 'upload' | 'text' | 'link';

export interface PaperImportFormProps {
  box_id: string;
  onPendingChange: (pending: boolean) => void;
  onImported: (paper: Paper, mode: PaperImportMode) => void;
  onCancel: () => void;
}

export const TITLE_MAX = 120;
export const SOURCE_MAX = 500;
export const MAX_PDF_BYTES = 20 * 1024 * 1024;
export const MAX_CAJ_BYTES = 50 * 1024 * 1024;

export const FIELD_CLASS =
  'w-full rounded-sm border border-border bg-surface px-3 text-sm text-ink placeholder:text-ink-muted transition-colors duration-fast ease-standard hover:border-ink-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent-ring';

export function isHttpUrl(value: string): boolean {
  try {
    const url = new URL(value);
    return url.protocol === 'http:' || url.protocol === 'https:';
  } catch {
    return false;
  }
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function ImportErrorNotice({
  copy,
  onRetry,
  retrying,
  retryLabel = '重试',
}: {
  copy: ApiErrorCopy;
  onRetry?: () => void;
  retrying?: boolean;
  retryLabel?: string;
}) {
  return (
    <div
      role="alert"
      className="rounded-md border border-error-border bg-error-soft px-3.5 py-3"
    >
      <p className="text-sm font-medium text-error">{copy.title}</p>
      <p className="mt-1 text-xs leading-relaxed text-ink-secondary">{copy.reason}</p>
      <p className="mt-1 text-xs leading-relaxed text-ink-muted">{copy.hint}</p>
      {onRetry ? (
        <Button
          type="button"
          variant="secondary"
          size="sm"
          className="mt-2.5"
          loading={retrying}
          onClick={onRetry}
        >
          {retryLabel}
        </Button>
      ) : null}
    </div>
  );
}