import { useEffect, useRef, useState } from 'react';
import * as Dialog from '@radix-ui/react-dialog';
import { useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { X } from 'lucide-react';
import type { Dataset } from '@/contracts/domain';
import { services } from '@/services';
import { unwrap } from '@/lib/errors';
import { getErrorMessage } from '@/lib/copy/error-codes';
import { consumeDebugFlag } from '@/lib/debug/flags';
import { useWorkspace } from '@/stores/workspace';
import { Button } from '@/components/ui/button';
import { ErrorState } from '@/components/ui/error-state';
import { toast } from '@/components/ui/toast';
import { FileDropzone } from '@/components/common/file-dropzone';
import {
  csvErrorMessage,
  precheckCsv,
  type CsvPrecheckResult,
} from './csv-precheck';

interface DatasetUploadDialogProps {
  box_id: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initialFile?: File | null;
}

type Phase = 'idle' | 'checking' | 'uploading' | 'creating';

const NAME_MAX = 120;

export function DatasetUploadDialog({
  box_id,
  open,
  onOpenChange,
  initialFile = null,
}: DatasetUploadDialogProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const pulseResourceOnce = useWorkspace((state) => state.pulseResourceOnce);

  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState('');
  const [precheck, setPrecheck] = useState<CsvPrecheckResult | null>(null);
  const [phase, setPhase] = useState<Phase>('idle');
  const [percent, setPercent] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const checkToken = useRef(0);

  const pending = phase === 'uploading' || phase === 'creating';

  useEffect(() => {
    if (!open) return;
    setFile(null);
    setName('');
    setPrecheck(null);
    setPhase('idle');
    setPercent(null);
    setError(null);
    const debugError = consumeDebugFlag('csv-error');
    if (debugError) {
      setError(getErrorMessage(debugError));
      return;
    }
    if (initialFile) void acceptFile(initialFile);
    // 只在打开时重置；acceptFile 内部状态在本次会话内维护。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  async function acceptFile(next: File | null) {
    const token = checkToken.current + 1;
    checkToken.current = token;
    setFile(next);
    setError(null);
    setPercent(null);
    setPrecheck(null);
    if (!next) {
      setName('');
      setPhase('idle');
      return;
    }
    setName(next.name.replace(/\.[^.]+$/, ''));
    setPhase('checking');
    const result = await precheckCsv(next);
    if (checkToken.current !== token) return;
    setPrecheck(result);
    setPhase('idle');
    if (!result.ok && result.message) setError(result.message);
  }

  function handleOpenChange(next: boolean) {
    if (!next && pending) return;
    onOpenChange(next);
  }

  function finish(dataset: Dataset) {
    void queryClient.invalidateQueries({ queryKey: ['datasets', box_id] });
    void queryClient.invalidateQueries({ queryKey: ['box', box_id] });
    pulseResourceOnce(box_id, dataset.id);
    toast(
      'success',
      '数据集已接收',
      dataset.processing_status === 'completed'
        ? '解析完成，正在打开数据集页面。'
        : '解析任务已开始，可在数据集页查看进度。',
    );
    onOpenChange(false);
    navigate(`/box/${box_id}/data/${dataset.id}`);
  }

  async function upload() {
    if (!file || !precheck?.ok || !name.trim() || pending) return;
    setError(null);
    setPhase('uploading');
    setPercent(0);
    try {
      const ticket = await services.uploads
        .createUploadTicket({
          name: file.name,
          size: file.size,
          mime: file.type || 'text/csv',
        })
        .then(unwrap);
      const stored = await services.uploads
        .putToStorage(ticket, file, (value) => setPercent(value))
        .then(unwrap);
      setPercent(100);
      setPhase('creating');
      const dataset = await services.datasets
        .createDataset(box_id, {
          file_id: stored.file_id,
          file_name: file.name,
          name: name.trim(),
        })
        .then(unwrap);
      if (dataset.processing_status === 'failed') {
        setPhase('idle');
        setPercent(null);
        setError(
          dataset.error
            ? getErrorMessage(dataset.error.code, dataset.error.message)
            : '数据集创建失败，请稍后重试。',
        );
        return;
      }
      finish(dataset);
    } catch (cause) {
      setError(csvErrorMessage(cause));
      setPhase('idle');
      setPercent(null);
    }
  }

  const canUpload = Boolean(file) && Boolean(precheck?.ok) && Boolean(name.trim());

  return (
    <Dialog.Root open={open} onOpenChange={handleOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-overlay data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=closed]:animate-out data-[state=closed]:fade-out-0" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 flex max-h-[calc(100dvh-2rem)] w-[min(560px,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 flex-col rounded-lg border border-border bg-surface shadow-md focus:outline-none data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95 data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=closed]:zoom-out-95">
          <header className="flex items-start justify-between gap-4 border-b border-border px-5 pb-3 pt-4">
            <div className="min-w-0">
              <Dialog.Title className="font-serif text-lg leading-tight tracking-tight text-ink">
                上传 CSV 数据集
              </Dialog.Title>
              <Dialog.Description className="mt-1 text-xs leading-relaxed text-ink-secondary">
                上传完成后由后端识别编码与字段；数据集页负责展示解析状态。
              </Dialog.Description>
            </div>
            <Button
              variant="ghost"
              size="icon"
              className="-mr-2 -mt-1 h-8 w-8 shrink-0"
              aria-label="关闭"
              disabled={pending}
              onClick={() => handleOpenChange(false)}
            >
              <X className="h-4 w-4" aria-hidden />
            </Button>
          </header>

          <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-5">
            <FileDropzone
              accept=".csv,text/csv"
              file={file}
              disabled={pending || phase === 'checking'}
              onSelect={(next) => void acceptFile(next)}
            />

            {phase === 'checking' ? (
              <p role="status" className="text-xs text-ink-secondary">
                正在检查文件结构…
              </p>
            ) : null}

            {precheck?.ok ? (
              <p className="text-xs text-ink-secondary nums">
                检测到 {precheck.row_count ?? 0} 行 · {precheck.column_count ?? 0} 列
              </p>
            ) : null}

            <div>
              <div className="flex items-baseline justify-between gap-3">
                <label htmlFor="dataset-name" className="text-sm font-medium text-ink">
                  数据集名称
                </label>
                <span className="text-xs text-ink-muted nums">
                  {name.length}/{NAME_MAX}
                </span>
              </div>
              <input
                id="dataset-name"
                value={name}
                maxLength={NAME_MAX}
                disabled={pending}
                autoComplete="off"
                placeholder="默认使用文件名"
                className="mt-2 h-10 w-full rounded-sm border border-border bg-surface px-3 text-sm text-ink placeholder:text-ink-muted transition-colors duration-fast ease-standard hover:border-ink-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent-ring disabled:pointer-events-none disabled:opacity-50"
                onChange={(event) => setName(event.target.value)}
              />
            </div>

            {percent !== null ? (
              <div>
                <div className="flex items-baseline justify-between gap-3 text-xs">
                  <span className="text-ink-secondary">
                    {phase === 'creating' ? '上传完成，正在创建数据集…' : '正在上传'}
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

            {error ? (
              <ErrorState
                variant="card"
                title="上传未完成"
                reason={error}
                hint="检查文件编码、大小与表头后重试；也可以先移除当前文件重新选择。"
                onRetry={
                  file && precheck?.ok && !pending ? () => void upload() : undefined
                }
                retryLabel="重试"
              />
            ) : null}
          </div>

          <footer className="flex items-center justify-end gap-2 border-t border-border px-5 py-4">
            <Button
              type="button"
              variant="secondary"
              disabled={pending}
              onClick={() => handleOpenChange(false)}
            >
              取消
            </Button>
            <Button
              type="button"
              loading={pending}
              disabled={!canUpload || pending}
              onClick={() => void upload()}
            >
              {phase === 'uploading' ? '上传中…' : phase === 'creating' ? '创建中…' : '上传'}
            </Button>
          </footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
