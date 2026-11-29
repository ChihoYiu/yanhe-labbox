import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Pencil, Plus, StickyNote, Trash2, X } from 'lucide-react';
import type { Note } from '@/contracts/domain';
import { services } from '@/services';
import { usePublicDemo } from '@/hooks/use-public-demo';
import { errorMessage, unwrap } from '@/lib/errors';
import { Button } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { EmptyState } from '@/components/ui/empty-state';
import { ErrorState } from '@/components/ui/error-state';
import { Skeleton } from '@/components/ui/skeleton';
import { toast } from '@/components/ui/toast';
import { useWorkspaceContext } from './workspace-context';
import { formatDateTime, WorkspacePage } from './page-shell';

export function NotesPage() {
  const { box_id } = useWorkspaceContext();
  const queryClient = useQueryClient();
  const key = ['notes', box_id] as const;
  const [title, setTitle] = useState('');
  const [content, setContent] = useState('');
  const [editing, setEditing] = useState<Note | null>(null);
  const [removeTarget, setRemoveTarget] = useState<Note | null>(null);

  const query = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => services.notes.list(box_id, { signal }).then(unwrap),
    enabled: Boolean(box_id),
  });

  function resetForm() {
    setEditing(null);
    setTitle('');
    setContent('');
  }

  const createMutation = useMutation({
    mutationFn: () =>
      services.notes
        .create(box_id, { title: title.trim() || undefined, content: content.trim() })
        .then(unwrap),
    onSuccess: () => {
      toast('success', '笔记已保存', '笔记会参与盒内检索与问答。');
      resetForm();
      void queryClient.invalidateQueries({ queryKey: key });
    },
    onError: (cause) => toast('error', '保存失败', errorMessage(cause)),
  });

  const updateMutation = useMutation({
    mutationFn: () =>
      services.notes
        .update(editing!.id, {
          title: title.trim() || undefined,
          content: content.trim(),
        })
        .then(unwrap),
    onSuccess: () => {
      toast('success', '笔记已更新');
      resetForm();
      void queryClient.invalidateQueries({ queryKey: key });
    },
    onError: (cause) => toast('error', '更新失败', errorMessage(cause)),
  });

  const removeMutation = useMutation({
    mutationFn: (note_id: string) => services.notes.remove(note_id).then(unwrap),
    onSuccess: () => {
      toast('success', '笔记已删除');
      void queryClient.invalidateQueries({ queryKey: key });
    },
    onError: (cause) => toast('error', '删除失败', errorMessage(cause)),
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!content.trim()) return;
    if (editing) updateMutation.mutate();
    else createMutation.mutate();
  }

  function startEdit(note: Note) {
    setEditing(note);
    setTitle(note.title ?? '');
    setContent(note.content);
  }

  const pending = createMutation.isPending || updateMutation.isPending;
  const publicDemo = usePublicDemo();

  return (
    <WorkspacePage>
      <p className="lab-kicker">笔记 · Notes</p>
      <h1 className="mt-3 font-serif text-3xl tracking-[-0.03em] text-ink sm:text-4xl">
        盒内笔记
      </h1>
      <p className="mt-2 max-w-[72ch] text-sm leading-7 text-ink-secondary">
        笔记是用户自己的记录，可参与盒内检索与问答；引用时会标记为「盒内记录」，不会冒充论文结论。
      </p>

      {publicDemo ? null : (
      <form onSubmit={submit} className="mt-6 border border-border bg-surface px-4 py-4">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-sm font-medium text-ink">
            {editing ? '编辑笔记' : '新建笔记'}
          </h2>
          {editing ? (
            <button
              type="button"
              onClick={resetForm}
              className="inline-flex items-center gap-1 text-xs text-ink-muted hover:text-ink"
            >
              <X className="h-3 w-3" aria-hidden />
              取消编辑
            </button>
          ) : null}
        </div>
        <input
          value={title}
          maxLength={120}
          placeholder="标题（可选）"
          aria-label="笔记标题"
          onChange={(event) => setTitle(event.target.value)}
          className="mt-3 h-9 w-full rounded-sm border border-border bg-bg px-3 text-sm text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent-ring"
        />
        <textarea
          value={content}
          rows={4}
          placeholder="记录实验现象、待核对条件或阅读摘录…"
          aria-label="笔记正文"
          onChange={(event) => setContent(event.target.value)}
          className="mt-2 w-full resize-y rounded-sm border border-border bg-bg px-3 py-2 text-sm leading-6 text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent-ring"
        />
        <div className="mt-3 flex justify-end">
          <Button type="submit" size="sm" loading={pending} disabled={!content.trim() || pending}>
            <Plus className="h-3.5 w-3.5" aria-hidden />
            {editing ? '保存修改' : '添加笔记'}
          </Button>
        </div>
      </form>
      )}

      <section className="mt-8">
        <div className="flex items-end justify-between border-b border-border pb-2">
          <h2 className="font-serif text-2xl tracking-[-0.02em] text-ink">全部笔记</h2>
          <span className="lab-mono text-[10px] text-ink-muted">{query.data?.length ?? 0}</span>
        </div>

        {query.isPending ? (
          <div className="mt-3 space-y-2">
            <Skeleton variant="paragraph" />
            <Skeleton variant="paragraph" />
          </div>
        ) : query.error ? (
          <ErrorState
            className="mt-3"
            variant="card"
            title="笔记加载失败"
            reason={errorMessage(query.error)}
            hint="检查后端是否在线后重试。"
            onRetry={() => void query.refetch()}
            retrying={query.isFetching}
          />
        ) : (query.data?.length ?? 0) === 0 ? (
          <EmptyState
            className="mt-3"
            icon={StickyNote}
            title="还没有笔记"
            description="把预实验、待核对条件或阅读摘录写下来；之后可以直接向 Agent 提问。"
          />
        ) : (
          <div className="mt-3 space-y-3">
            {query.data?.map((note) => (
              <article key={note.id} className="border border-border bg-surface px-4 py-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h3 className="text-sm font-medium text-ink">
                      {note.title || '未命名笔记'}
                    </h3>
                    <p className="mt-0.5 lab-mono text-[9px] uppercase tracking-[0.08em] text-ink-muted">
                      {formatDateTime(note.updated_at)} · {note.source}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      aria-label="编辑笔记"
                      className="h-7 w-7"
                      onClick={() => startEdit(note)}
                    >
                      <Pencil className="h-3.5 w-3.5" aria-hidden />
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      aria-label="删除笔记"
                      className="h-7 w-7 text-error"
                      onClick={() => setRemoveTarget(note)}
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden />
                    </Button>
                  </div>
                </div>
                <p className="mt-2 whitespace-pre-wrap text-sm leading-7 text-ink-secondary">
                  {note.content}
                </p>
              </article>
            ))}
          </div>
        )}
      </section>

      <ConfirmDialog
        open={Boolean(removeTarget)}
        onOpenChange={(open) => {
          if (!open) setRemoveTarget(null);
        }}
        title="删除这条笔记？"
        description={removeTarget?.title || removeTarget?.content.slice(0, 80) || ''}
        confirmLabel="删除"
        destructive
        onConfirm={async () => {
          if (removeTarget) await removeMutation.mutateAsync(removeTarget.id);
          setRemoveTarget(null);
        }}
      />
    </WorkspacePage>
  );
}
