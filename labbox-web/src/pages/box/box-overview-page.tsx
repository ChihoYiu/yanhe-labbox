import { useState, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import {
  ArrowUpRight,
  FilePlus2,
  FileText,
  FolderOpen,
  LineChart,
  RefreshCw,
  Table2,
  Trash2,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { toast } from '@/components/ui/toast';
import { services } from '@/services';
import { usePublicDemo } from '@/hooks/use-public-demo';
import { unwrap } from '@/lib/errors';
import { EmptyState } from '@/components/ui/empty-state';
import { Skeleton } from '@/components/ui/skeleton';
import { StatusBadge } from '@/components/ui/status-badge';
import { ImportPaperDialog } from '@/components/box/import-paper-dialog';
import { useWorkspaceContext } from './workspace-context';
import { formatDate, WorkspacePage } from './page-shell';

export function BoxOverviewPage() {
  const publicDemo = usePublicDemo();
  const { box_id, box, papers, datasets, analyses, refetchAll } = useWorkspaceContext();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [importOpen, setImportOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [reextractBusy, setReextractBusy] = useState(false);

  async function reextractExperiments() {
    setReextractBusy(true);
    try {
      const result = await services.papers.reextractBoxExperiments(box_id).then(unwrap);
      refetchAll();
      toast('success', '实验信息已重抽取', `共生成 ${result.experiments} 条实验记录。`);
    } catch (cause) {
      toast('error', '重抽取失败', cause instanceof Error ? cause.message : '请稍后重试。');
    } finally {
      setReextractBusy(false);
    }
  }

  async function deleteBox() {
    try {
      await services.boxes.removeBox(box_id).then(unwrap);
      void queryClient.invalidateQueries({ queryKey: ['boxes'] });
      toast('success', '盒子已删除', '论文、数据、分析、问答和笔记已级联清理。');
      setDeleteOpen(false);
      navigate('/');
    } catch (cause) {
      toast('error', '删除盒子失败', cause instanceof Error ? cause.message : '请稍后重试。');
    }
  }

  if (!box) {
    return (
      <WorkspacePage>
        <Skeleton className="h-3 w-20" />
        <Skeleton className="mt-4 h-10 w-3/5" />
        <Skeleton className="mt-3 h-3 w-1/3" />
        <div className="mt-8 grid grid-cols-3 gap-4 border-y border-border py-4">
          {[0, 1, 2].map((index) => (
            <Skeleton key={index} variant="stat-block" />
          ))}
        </div>
        <Skeleton className="mt-8" variant="chart" />
      </WorkspacePage>
    );
  }

  const failedPapers = (papers ?? []).filter((paper) => paper.processing_status === 'failed');
  const total = (papers?.length ?? 0) + (datasets?.length ?? 0) + (analyses?.length ?? 0);

  const tiles = [
    {
      label: 'Papers',
      count: papers?.length,
      icon: FileText,
      tone: 'var(--spectrum-1)',
      to: papers?.[0] ? `/box/${box_id}/paper/${papers[0].id}` : null,
    },
    {
      label: 'Datasets',
      count: datasets?.length,
      icon: Table2,
      tone: 'var(--spectrum-2)',
      to: datasets?.[0] ? `/box/${box_id}/data/${datasets[0].id}` : null,
    },
    {
      label: 'Analyses',
      count: analyses?.length,
      icon: LineChart,
      tone: 'var(--spectrum-3)',
      to: analyses?.[0] ? `/box/${box_id}/analysis/${analyses[0].id}` : null,
    },
  ];

  function ResourceRow({
    to,
    icon: Icon,
    title,
    meta,
    badge,
  }: {
    to: string;
    icon: typeof FileText;
    title: string;
    meta: string;
    badge?: ReactNode;
  }) {
    return (
      <Link
        to={to}
        className="group grid grid-cols-[1.25rem_minmax(0,1fr)_auto] items-center gap-3 border-b border-border py-3.5 transition-colors duration-fast ease-out hover:border-ink-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent-ring"
      >
        <Icon className="h-3.5 w-3.5 text-ink-muted" aria-hidden />
        <span className="min-w-0 truncate text-sm text-ink group-hover:text-accent-ink">
          {title}
        </span>
        <span className="flex items-center gap-3">
          {badge}
          <span className="lab-mono text-[10px] uppercase tracking-[0.08em] text-ink-muted">
            {meta}
          </span>
          <ArrowUpRight
            className="h-3 w-3 text-ink-muted transition-transform duration-fast ease-out group-hover:-translate-y-0.5 group-hover:translate-x-0.5"
            aria-hidden
          />
        </span>
      </Link>
    );
  }

  return (
    <WorkspacePage>
      <p className="lab-kicker">课题盒子 · Project box</p>
      <h1 className="mt-3 min-w-0 max-w-3xl text-balance font-serif text-3xl leading-[1.08] tracking-[-0.035em] text-ink [overflow-wrap:anywhere] sm:text-5xl">
        {box.name}
      </h1>
      <p className="lab-measure mt-4 text-[15px] leading-7 text-ink-secondary">
        {box.description || '这个盒子还没有写简介。'}
      </p>

      <div className="lab-mono mt-4 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[10px] uppercase tracking-[0.1em] text-ink-muted">
        <span>创建 {formatDate(box.created_at)}</span>
        <span aria-hidden>/</span>
        <span>更新 {formatDate(box.updated_at)}</span>
        {failedPapers.length > 0 ? (
          <StatusBadge status="warn">{failedPapers.length} 篇解析失败</StatusBadge>
        ) : null}
      </div>

      {publicDemo ? null : (
        <div className="mt-5 flex flex-wrap items-center gap-2">
          <Button
            variant="secondary"
            size="sm"
            loading={reextractBusy}
            disabled={reextractBusy || (papers?.length ?? 0) === 0}
            onClick={() => void reextractExperiments()}
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden />
            重抽取全部实验
          </Button>
          <Button
            variant="danger"
            size="sm"
            onClick={() => setDeleteOpen(true)}
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden />
            删除盒子
          </Button>
        </div>
      )}

      <div className="mt-8 grid grid-cols-3 border-y border-border">
        {tiles.map((tile) => {
          const Icon = tile.icon;
          const content = (
            <>
              <span
                className="absolute inset-x-0 top-0 h-0.5 origin-left scale-x-0 transition-transform duration-500 ease-out group-hover:scale-x-100"
                style={{ background: tile.tone }}
                aria-hidden
              />
              <div className="flex items-center gap-1.5">
                <Icon className="h-3 w-3" style={{ color: tile.tone }} aria-hidden />
                <span className="lab-mono text-[10px] uppercase tracking-[0.12em] text-ink-muted">
                  {tile.label}
                </span>
              </div>
              <p className="mt-2 font-serif text-3xl leading-none text-ink nums">
                {tile.count ?? '—'}
              </p>
            </>
          );

          return tile.to ? (
            <Link
              key={tile.label}
              to={tile.to}
              className="group relative overflow-hidden border-r border-border px-4 py-4 last:border-r-0 transition-colors duration-fast ease-out hover:bg-paper-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent-ring"
            >
              {content}
            </Link>
          ) : (
            <div
              key={tile.label}
              className="group relative overflow-hidden border-r border-border px-4 py-4 last:border-r-0"
            >
              {content}
            </div>
          );
        })}
      </div>

      <section className="mt-12">
        <div className="flex items-end justify-between gap-4 border-b border-border pb-3">
          <div>
            <p className="lab-kicker">Materials</p>
            <h2 className="mt-1.5 font-serif text-2xl tracking-[-0.02em] text-ink">
              盒内资料
            </h2>
          </div>
          <span className="lab-mono pb-1 text-[10px] text-ink-muted">
            {total} items
          </span>
        </div>

        {total === 0 ? (
          <>
            <EmptyState
              className="mt-4"
              icon={FolderOpen}
              title="盒子里还没有资料"
              description="下一步：先导入一篇论文的正文。系统会按空行分段解析，之后可以继续补充数据与生成分析。"
              action={
                publicDemo ? undefined : (
                  <Button onClick={() => setImportOpen(true)}>
                    <FilePlus2 className="h-4 w-4" aria-hidden />
                    粘贴正文导入论文
                  </Button>
                )
              }
            />
            <p className="mt-2 text-xs leading-relaxed text-ink-muted">
              导入论文后可上传 CSV、保存变量映射并检查可比性；分析结果会写入「分析记录」。
            </p>
          </>
        ) : (
          <div className="mt-2">
            {failedPapers.map((paper) => (
              <ResourceRow
                key={paper.id}
                to={`/box/${box_id}/paper/${paper.id}`}
                icon={FileText}
                title={paper.title ?? '未命名论文'}
                meta={paper.year ? String(paper.year) : '—'}
                badge={<StatusBadge status="error">解析失败</StatusBadge>}
              />
            ))}
            {(papers ?? [])
              .filter((paper) => paper.processing_status !== 'failed')
              .map((paper) => (
                <ResourceRow
                  key={paper.id}
                  to={`/box/${box_id}/paper/${paper.id}`}
                  icon={FileText}
                  title={paper.title ?? '未命名论文'}
                  meta={paper.year ? String(paper.year) : '—'}
                />
              ))}
            {(datasets ?? []).map((dataset) => (
              <ResourceRow
                key={dataset.id}
                to={`/box/${box_id}/data/${dataset.id}`}
                icon={Table2}
                title={dataset.file_name}
                meta={`${dataset.row_count} rows`}
              />
            ))}
            {(analyses ?? []).map((analysis) => (
              <ResourceRow
                key={analysis.id}
                to={`/box/${box_id}/analysis/${analysis.id}`}
                icon={LineChart}
                title={analysis.title}
                meta={formatDate(analysis.created_at)}
              />
            ))}
          </div>
        )}
      </section>

      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title="删除这个盒子？"
        description={`将删除「${box.name}」以及盒内论文、证据、实验信息、数据、分析、问答和笔记，且无法撤销。`}
        confirmLabel="删除盒子"
        destructive
        onConfirm={async () => {
          await deleteBox();
        }}
      />

      <ImportPaperDialog box_id={box_id} open={importOpen} onOpenChange={setImportOpen} />
    </WorkspacePage>
  );
}
