import { useEffect, useRef, useState, type DragEvent } from 'react';
import { FileText, Upload, X } from 'lucide-react';
import { services } from '@/services';
import { ApiCallError, unwrap } from '@/lib/errors';
import { getApiErrorCopy, type ApiErrorCopy } from '@/lib/api-error-copy';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import {
  ImportErrorNotice,
  MAX_CAJ_BYTES,
  MAX_PDF_BYTES,
  formatFileSize,
  type PaperImportFormProps,
} from './paper-import-shared';

function validatePaperFile(file: File): string | null {
  if (file.size <= 0) return '这个文件是空的，请重新选择。';
  const isCaj = /\.caj$/i.test(file.name);
  const isPdf = file.type === 'application/pdf' || /\.pdf$/i.test(file.name);
  if (!isPdf && !isCaj) {
    return '只支持 PDF 或 CAJ 文件；如果是 Word 或网页，请改用「粘贴文本」。';
  }
  const limit = isCaj ? MAX_CAJ_BYTES : MAX_PDF_BYTES;
  if (file.size > limit) {
    return `文件为 ${formatFileSize(file.size)}，超过 ${Math.round(limit / 1024 / 1024)} MB 上限，请压缩或拆分后再上传。`;
  }
  return null;
}


export function UploadPaperForm({
  box_id,
  onPendingChange,
  onImported,
  onCancel,
}: PaperImportFormProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [phase, setPhase] = useState<'idle' | 'uploading' | 'creating'>('idle');
  const [percent, setPercent] = useState<number | null>(null);
  const [errorCopy, setErrorCopy] = useState<ApiErrorCopy | null>(null);
  const [retryable, setRetryable] = useState(false);

  const pending = phase !== 'idle';

  useEffect(() => {
    onPendingChange(pending);
  }, [onPendingChange, pending]);

  function acceptFile(candidate: File | undefined) {
    if (!candidate) return;
    setErrorCopy(null);
    setRetryable(false);
    setPercent(null);
    const issue = validatePaperFile(candidate);
    if (issue) {
      setFile(null);
      setFileError(issue);
      return;
    }
    setFile(candidate);
    setFileError(null);
  }

  function handleDragOver(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    if (!pending) setDragging(true);
  }

  function handleDragLeave(event: DragEvent<HTMLDivElement>) {
    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
      setDragging(false);
    }
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    if (pending) return;
    acceptFile(event.dataTransfer.files[0]);
  }

  async function handleUpload() {
    if (!file || pending) return;
    setErrorCopy(null);
    setRetryable(false);
    setPercent(0);
    setPhase('uploading');
    try {
      const ticket = await services.uploads
        .createUploadTicket({ name: file.name, size: file.size, mime: file.type })
        .then(unwrap);
      const { file_id } = await services.uploads
        .putToStorage(ticket, file, (value) => setPercent(value))
        .then(unwrap);
      setPercent(100);
      setPhase('creating');
      const paper = await services.papers
        .createFromFile(box_id, { file_id, file_name: file.name })
        .then(unwrap);
      onImported(paper, 'upload');
    } catch (cause) {
      setErrorCopy(getApiErrorCopy(cause));
      setRetryable(cause instanceof ApiCallError ? cause.retryable : true);
      setPercent(null);
    } finally {
      setPhase('idle');
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-5">
        {!file ? (
          <div
            role="button"
            tabIndex={0}
            aria-label="选择或拖入 PDF 或 CAJ 文件"
            aria-disabled={pending || undefined}
            onClick={() => {
              if (!pending) inputRef.current?.click();
            }}
            onKeyDown={(event) => {
              if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                if (!pending) inputRef.current?.click();
              }
            }}
            onDragEnter={handleDragOver}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
            className={cn(
              'flex cursor-pointer flex-col items-center rounded-lg border border-dashed px-6 py-10 text-center transition-colors duration-fast ease-standard',
              'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring',
              dragging
                ? 'border-accent bg-accent-soft'
                : 'border-border hover:border-ink-muted hover:bg-bg',
              pending && 'pointer-events-none opacity-60',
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
            <p className="mt-3 text-sm text-ink">
              {dragging ? '松手即可加入这份论文' : '把 PDF / CAJ 拖到这里，或点击选择'}
            </p>
            <p className="mt-1 text-xs leading-relaxed text-ink-muted">
              支持带文本层的 PDF，以及知网 CAJ（单个文件不超过 20 MB / 50 MB）。
              <br />
              上传后会自动解析并加入资料树。
            </p>
          </div>
        ) : (
          <div className="rounded-md border border-border bg-bg px-3.5 py-3">
            <div className="flex items-center gap-3">
              <FileText className="h-5 w-5 shrink-0 text-ink-muted" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm text-ink" title={file.name}>
                  {file.name}
                </p>
                <p className="mt-0.5 text-xs text-ink-muted nums">
                  {formatFileSize(file.size)} · {/\.caj$/i.test(file.name) ? 'CAJ' : 'PDF'}
                </p>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="h-7 w-7 shrink-0"
                aria-label="移除已选文件"
                disabled={pending}
                onClick={() => {
                  setFile(null);
                  setFileError(null);
                  setErrorCopy(null);
                  setPercent(null);
                  if (inputRef.current) inputRef.current.value = '';
                }}
              >
                <X className="h-3.5 w-3.5" aria-hidden />
              </Button>
            </div>

            {percent !== null ? (
              <div className="mt-3">
                <div className="flex items-baseline justify-between gap-3 text-xs">
                  <span className="text-ink-secondary">
                    {phase === 'creating' ? '上传完成，正在创建论文…' : '正在上传'}
                  </span>
                  <span className="text-ink-muted nums">{percent}%</span>
                </div>
                <div
                  role="progressbar"
                  aria-label="上传进度"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={percent}
                  className="mt-1.5 h-0.5 w-full overflow-hidden rounded-full bg-border"
                >
                  <div
                    className="h-full bg-accent transition-[width] duration-fast ease-standard"
                    style={{ width: `${percent}%` }}
                  />
                </div>
              </div>
            ) : null}
          </div>
        )}

        <input
          ref={inputRef}
          type="file"
          accept=".pdf,.caj,application/pdf,application/caj"
          aria-label="选择 PDF 或 CAJ 文件"
          className="sr-only"
          onChange={(event) => {
            acceptFile(event.target.files?.[0]);
            event.target.value = '';
          }}
        />

        {fileError ? (
          <p role="alert" className="text-xs leading-relaxed text-error">
            {fileError}
          </p>
        ) : null}

        {errorCopy ? (
          <ImportErrorNotice
            copy={errorCopy}
            onRetry={retryable && file ? () => void handleUpload() : undefined}
            retrying={pending}
            retryLabel="重试上传"
          />
        ) : null}
      </div>

      <footer className="flex items-center justify-end gap-2 border-t border-border px-5 py-4">
        <Button type="button" variant="secondary" disabled={pending} onClick={onCancel}>
          取消
        </Button>
        {file ? (
          <Button
            type="button"
            loading={pending}
            disabled={!file || pending}
            onClick={() => void handleUpload()}
          >
            {phase === 'creating'
              ? '创建论文…'
              : phase === 'uploading'
                ? '上传中…'
                : '上传并解析'}
          </Button>
        ) : null}
      </footer>
    </div>
  );
}