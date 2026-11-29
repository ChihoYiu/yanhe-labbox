import { useEffect, useState } from 'react';
import * as Dialog from '@radix-ui/react-dialog';
import { useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { FileUp, Link2, X, PenLine } from 'lucide-react';
import type { Paper } from '@/contracts/domain';
import { Button } from '@/components/ui/button';
import { toast } from '@/components/ui/toast';
import { useWorkspace } from '@/stores/workspace';
import { cn } from '@/lib/utils';
import { UploadPaperForm } from './upload-paper-form';
import { TextPaperForm } from './text-paper-form';
import { LinkPaperForm } from './link-paper-form';
import type { PaperImportMode } from './paper-import-shared';

const MODES: Array<{
  id: PaperImportMode;
  label: string;
  icon: typeof FileUp;
  title: string;
  description: string;
}> = [
  {
    id: 'upload',
    label: '上传 PDF',
    icon: FileUp,
    title: '上传 PDF 论文',
    description: '先上传到对象存储，再创建论文并自动解析；解析进度可在阅读区查看。',
  },
  {
    id: 'text',
    label: '粘贴文本',
    icon: PenLine,
    title: '粘贴正文导入论文',
    description: '逐段粘贴正文即可开始；系统会按空行分段，导入后自动解析。',
  },
  {
    id: 'link',
    label: '登记链接',
    icon: Link2,
    title: '登记论文链接',
    description: '从 DOI 或 arXiv 链接解析题录信息，确认标题、作者与年份后再入库。',
  },
];

interface ImportPaperDialogProps {
  box_id: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initialMode?: PaperImportMode;
}

export function ImportPaperDialog({
  box_id,
  open,
  onOpenChange,
  initialMode = 'text',
}: ImportPaperDialogProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const pulseResourceOnce = useWorkspace((state) => state.pulseResourceOnce);
  const [mode, setMode] = useState<PaperImportMode>(initialMode);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    if (open) {
      setMode(initialMode);
      setPending(false);
    }
  }, [open, initialMode]);

  const active = MODES.find((item) => item.id === mode) ?? MODES[1];

  function handleOpenChange(next: boolean) {
    if (!next && pending) return;
    onOpenChange(next);
  }

  function handleImported(paper: Paper, importedAs: PaperImportMode) {
    queryClient.setQueryData<Paper[]>(['papers', box_id], (previous) =>
      previous ? [paper, ...previous.filter((item) => item.id !== paper.id)] : [paper],
    );
    queryClient.setQueryData(['paper', paper.id], paper);
    void queryClient.invalidateQueries({ queryKey: ['papers', box_id] });
    void queryClient.invalidateQueries({ queryKey: ['box', box_id] });

    pulseResourceOnce(box_id, paper.id);
    const how =
      importedAs === 'upload' ? 'PDF 已上传' : importedAs === 'text' ? '正文已导入' : '链接已登记';
    toast('success', `${how}，论文已入库`, '资料树中已高亮这篇论文，正在打开阅读区。');

    onOpenChange(false);
    navigate(`/box/${box_id}/paper/${paper.id}`);
  }

  return (
    <Dialog.Root open={open} onOpenChange={handleOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-overlay data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=closed]:animate-out data-[state=closed]:fade-out-0" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 flex max-h-[calc(100dvh-2rem)] w-[min(600px,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 flex-col rounded-lg border border-border bg-surface shadow-md focus:outline-none data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95 data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=closed]:zoom-out-95">
          <header className="flex items-start justify-between gap-4 border-b border-border px-5 pb-3 pt-4">
            <div className="min-w-0">
              <Dialog.Title className="font-serif text-lg leading-tight tracking-tight text-ink">
                {active.title}
              </Dialog.Title>
              <Dialog.Description className="mt-1 text-xs leading-relaxed text-ink-secondary">
                {active.description}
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

          <div
            role="tablist"
            aria-label="导入方式"
            className="flex gap-1 border-b border-border px-5 py-2"
          >
            {MODES.map((item) => {
              const Icon = item.icon;
              const selected = item.id === mode;
              return (
                <button
                  key={item.id}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  disabled={pending}
                  onClick={() => setMode(item.id)}
                  className={cn(
                    'inline-flex items-center gap-1.5 rounded-sm px-2.5 py-1.5 text-xs font-medium transition-colors duration-fast ease-standard',
                    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring focus-visible:ring-offset-2 focus-visible:ring-offset-surface',
                    'disabled:pointer-events-none disabled:opacity-50',
                    selected
                      ? 'bg-accent-soft text-accent'
                      : 'text-ink-secondary hover:bg-bg hover:text-ink',
                  )}
                >
                  <Icon className="h-3.5 w-3.5" aria-hidden />
                  {item.label}
                </button>
              );
            })}
          </div>

          <div
            id={`import-panel-${mode}`}
            role="tabpanel"
            aria-label={active.label}
            className="flex min-h-0 flex-1 flex-col"
          >
            {mode === 'upload' ? (
              <UploadPaperForm
                key="upload"
                box_id={box_id}
                onPendingChange={setPending}
                onImported={handleImported}
                onCancel={() => handleOpenChange(false)}
              />
            ) : mode === 'text' ? (
              <TextPaperForm
                key="text"
                box_id={box_id}
                onPendingChange={setPending}
                onImported={handleImported}
                onCancel={() => handleOpenChange(false)}
              />
            ) : (
              <LinkPaperForm
                key="link"
                box_id={box_id}
                onPendingChange={setPending}
                onImported={handleImported}
                onCancel={() => handleOpenChange(false)}
              />
            )}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}