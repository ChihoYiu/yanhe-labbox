import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { AnimatePresence, motion } from 'framer-motion';
import { useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle,
  ArrowUpRight,
  ChartLine,
  FileText,
  FileUp,
  LayoutDashboard,
  Link2,
  Loader2,
  Maximize2,
  MoreHorizontal,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  PenLine,
  Pencil,
  Plus,
  Search,
  StickyNote,
  Table2,
  Trash2,
  X,
  type LucideIcon,
} from 'lucide-react';
import type { AnalysisResult, Dataset, Paper } from '@/contracts/domain';
import { services } from '@/services';
import { WhiteboardDialog } from './whiteboard-dialog';
import { unwrap } from '@/lib/errors';
import { useWorkspace } from '@/stores/workspace';
import { useIsDesktop } from '@/hooks/use-media-query';
import { usePublicDemo } from '@/hooks/use-public-demo';
import { useFocusTrap } from '@/hooks/use-focus-trap';
import { useShortcut } from '@/hooks/use-shortcuts';
import { EASE_STANDARD, DURATION } from '@/lib/motion';
import { cn } from '@/lib/utils';
import { Tooltip } from '@/components/ui/tooltip';
import { Skeleton } from '@/components/ui/skeleton';
import { ErrorState } from '@/components/ui/error-state';
import { getApiErrorCopy } from '@/lib/api-error-copy';
import { ApiCallError } from '@/lib/errors';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { toast } from '@/components/ui/toast';
import { RenameDialog } from './rename-dialog';
import { ImportPaperDialog } from '@/components/box/import-paper-dialog';
import { DatasetUploadDialog } from '@/components/dataset/dataset-upload-dialog';
import type { PaperImportMode } from '@/components/box/paper-import-shared';

type NodeKind = 'paper' | 'dataset' | 'analysis';
type NodeStatus = 'loading' | 'failed' | 'review';

interface ResourceNode {
  kind: NodeKind;
  id: string;
  title: string;
  path: string;
  icon: LucideIcon;
  status?: NodeStatus;
  statusHint?: string;
}

interface RenameTarget extends ResourceNode {
  label: string;
  maxLength: number;
}

interface ResourceTreeProps {
  box_id: string;
  papers: Paper[] | undefined;
  datasets: Dataset[] | undefined;
  analyses: AnalysisResult[] | undefined;
  reviewDatasetIds?: ReadonlySet<string>;
  isLoading: boolean;
  error: unknown;
  onRetry: () => void;
}

const KIND_LABEL: Record<NodeKind, string> = {
  paper: '论文',
  dataset: '数据集',
  analysis: '分析记录',
};

const RENAME_FIELD: Record<NodeKind, { label: string; maxLength: number }> = {
  paper: { label: '论文标题', maxLength: 120 },
  dataset: { label: '数据集文件名', maxLength: 120 },
  analysis: { label: '分析记录名称', maxLength: 60 },
};

const MENU_WIDTH = 168;

function StatusMarker({ status, hint }: { status?: NodeStatus; hint?: string }) {
  if (!status) return null;

  if (status === 'loading') {
    return (
      <Tooltip label={hint ?? '正在解析'} side="top">
        <Loader2
          className="h-3 w-3 animate-spin text-ink-muted"
          aria-label={hint ?? '正在解析'}
        />
      </Tooltip>
    );
  }

  if (status === 'failed') {
    return (
      <Tooltip label={hint ?? '解析失败'} side="top">
        <AlertCircle className="h-3.5 w-3.5 text-error" aria-label="解析失败" />
      </Tooltip>
    );
  }

  return (
    <Tooltip label={hint ?? '有变量映射待核对'} side="top">
      <span
        role="img"
        aria-label={hint ?? '待核对'}
        className="block h-1.5 w-1.5 rounded-full bg-warn"
      />
    </Tooltip>
  );
}

interface NodeMenuProps {
  node: ResourceNode;
  onOpen: () => void;
  onRename: () => void;
  onRemove: () => void;
}

function NodeMenu({ node, onOpen, onRename, onRemove }: NodeMenuProps) {
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState<{ top: number; left: number } | null>(
    null,
  );

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node;
      if (menuRef.current?.contains(target)) return;
      if (triggerRef.current?.contains(target)) return;
      setOpen(false);
    };
    const close = () => setOpen(false);
    window.addEventListener('pointerdown', onPointerDown);
    window.addEventListener('scroll', close, true);
    window.addEventListener('resize', close);
    return () => {
      window.removeEventListener('pointerdown', onPointerDown);
      window.removeEventListener('scroll', close, true);
      window.removeEventListener('resize', close);
    };
  }, [open]);

  useShortcut(
    'escape',
    () => {
      setOpen(false);
      triggerRef.current?.focus();
    },
    { enabled: open },
  );

  function toggleMenu() {
    if (open) {
      setOpen(false);
      return;
    }
    const rect = triggerRef.current?.getBoundingClientRect();
    if (!rect) return;
    setPosition({
      top: Math.min(rect.bottom + 4, window.innerHeight - 200),
      left: Math.min(
        Math.max(8, rect.right - MENU_WIDTH),
        window.innerWidth - MENU_WIDTH - 8,
      ),
    });
    setOpen(true);
  }

  function run(action: () => void) {
    setOpen(false);
    action();
  }

  const itemClass =
    'flex w-full items-center gap-2 rounded-sm px-2.5 py-1.5 text-left text-xs text-ink-secondary transition-colors duration-fast ease-standard hover:bg-bg hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent-ring';

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        aria-label={`更多操作：${node.title}`}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={toggleMenu}
        className={cn(
          'inline-flex h-6 w-6 items-center justify-center rounded-sm text-ink-muted transition-opacity duration-fast ease-standard',
          'hover:bg-bg hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring',
          'opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100',
          open && 'opacity-100',
        )}
      >
        <MoreHorizontal className="h-3.5 w-3.5" aria-hidden />
      </button>
      {open && position
        ? createPortal(
            <div
              ref={menuRef}
              role="menu"
              aria-label={`${node.title} 的操作`}
              style={{
                position: 'fixed',
                top: position.top,
                left: position.left,
                width: MENU_WIDTH,
              }}
              className="z-[70] rounded-md border border-border bg-surface p-1 shadow-md"
            >
              <button
                type="button"
                role="menuitem"
                autoFocus
                className={itemClass}
                onClick={() => run(onOpen)}
              >
                <ArrowUpRight className="h-3.5 w-3.5" aria-hidden />
                打开
              </button>
              <button
                type="button"
                role="menuitem"
                className={itemClass}
                onClick={() => run(onRename)}
              >
                <Pencil className="h-3.5 w-3.5" aria-hidden />
                重命名
              </button>
              <div className="my-1 h-px bg-border" role="separator" />
              <button
                type="button"
                role="menuitem"
                className={cn(itemClass, 'text-error hover:bg-error-soft hover:text-error')}
                onClick={() => run(onRemove)}
              >
                <Trash2 className="h-3.5 w-3.5" aria-hidden />
                移除
              </button>
            </div>,
            document.body,
          )
        : null}
    </>
  );
}

function ImportMenu({
  onSelect,
  onSelectCsv,
}: {
  onSelect: (mode: PaperImportMode) => void;
  onSelectCsv: () => void;
}) {
  const publicDemo = usePublicDemo();
  if (publicDemo) return null;
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState<{ top: number; left: number } | null>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node;
      if (menuRef.current?.contains(target)) return;
      if (triggerRef.current?.contains(target)) return;
      setOpen(false);
    };
    const close = () => setOpen(false);
    window.addEventListener('pointerdown', onPointerDown);
    window.addEventListener('scroll', close, true);
    window.addEventListener('resize', close);
    return () => {
      window.removeEventListener('pointerdown', onPointerDown);
      window.removeEventListener('scroll', close, true);
      window.removeEventListener('resize', close);
    };
  }, [open]);

  useShortcut(
    'escape',
    () => {
      setOpen(false);
      triggerRef.current?.focus();
    },
    { enabled: open },
  );

  function toggleMenu() {
    if (open) {
      setOpen(false);
      return;
    }
    const rect = triggerRef.current?.getBoundingClientRect();
    if (!rect) return;
    setPosition({
      top: Math.min(rect.bottom + 4, window.innerHeight - 152),
      left: Math.max(8, Math.min(rect.left, window.innerWidth - 184)),
    });
    setOpen(true);
  }

  function run(mode: PaperImportMode) {
    setOpen(false);
    onSelect(mode);
  }

  function runCsv() {
    setOpen(false);
    onSelectCsv();
  }

  const itemClass =
    'flex w-full items-center gap-2 rounded-sm px-2.5 py-1.5 text-left text-xs text-ink-secondary transition-colors duration-fast ease-standard hover:bg-bg hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent-ring';

  return (
    <>
      <Tooltip label="导入论文">
        <button
          ref={triggerRef}
          type="button"
          aria-label="导入论文"
          aria-haspopup="menu"
          aria-expanded={open}
          onClick={toggleMenu}
          className={cn(
            'inline-flex h-7 w-7 items-center justify-center rounded-sm text-ink-secondary transition-colors duration-fast ease-standard',
            'hover:bg-surface hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring',
            open && 'bg-surface text-ink',
          )}
        >
          <Plus className="h-4 w-4" aria-hidden />
        </button>
      </Tooltip>
      {open && position
        ? createPortal(
            <div
              ref={menuRef}
              role="menu"
              aria-label="导入论文"
              style={{ position: 'fixed', top: position.top, left: position.left, width: 176 }}
              className="z-[70] rounded-md border border-border bg-surface p-1 shadow-md"
            >
              <button
                type="button"
                role="menuitem"
                autoFocus
                className={itemClass}
                onClick={() => run('upload')}
              >
                <FileUp className="h-3.5 w-3.5" aria-hidden />
                上传 PDF
              </button>
              <button
                type="button"
                role="menuitem"
                className={itemClass}
                onClick={() => run('text')}
              >
                <PenLine className="h-3.5 w-3.5" aria-hidden />
                粘贴文本
              </button>
              <button
                type="button"
                role="menuitem"
                className={itemClass}
                onClick={() => run('link')}
              >
                <Link2 className="h-3.5 w-3.5" aria-hidden />
                登记链接
              </button>
              <div className="my-1 h-px bg-border" role="separator" />
              <button
                type="button"
                role="menuitem"
                className={itemClass}
                onClick={runCsv}
              >
                <Table2 className="h-3.5 w-3.5" aria-hidden />
                上传 CSV
              </button>
            </div>,
            document.body,
          )
        : null}
    </>
  );
}

function TreeNode({
  node,
  active,
  pulse = false,
  onNavigate,
  onOpen,
  onRename,
  onRemove,
}: {
  node: ResourceNode;
  active: boolean;
  pulse?: boolean;
  onNavigate?: () => void;
  onOpen: () => void;
  onRename: () => void;
  onRemove: () => void;
}) {
  const Icon = node.icon;

  return (
    <div
      className={cn(
        'group relative flex items-center transition-colors duration-fast ease-out',
        active
          ? 'text-ink'
          : 'text-ink-secondary hover:bg-paper-3 hover:text-ink',
        pulse && 'animate-pulse-highlight',
      )}
    >
      {active ? (
        <span
          className="absolute inset-y-1 left-0 w-0.5 rounded-full bg-accent"
          aria-hidden
        />
      ) : null}
      <Link
        to={node.path}
        onClick={onNavigate}
        aria-current={active ? 'page' : undefined}
        className="flex min-w-0 flex-1 items-center gap-2 py-1.5 pl-2 pr-1 text-[13px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent-ring"
      >
        <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden />
        <span className="min-w-0 flex-1 truncate" title={node.title}>
          {node.title}
        </span>
      </Link>
      <span className="flex shrink-0 items-center gap-0.5 pr-1">
        <StatusMarker status={node.status} hint={node.statusHint} />
        <NodeMenu
          node={node}
          onOpen={onOpen}
          onRename={onRename}
          onRemove={onRemove}
        />
      </span>
    </div>
  );
}

function SectionLabel({
  children,
  count,
  hint,
  tone,
}: {
  children: string;
  count?: number;
  hint?: string;
  tone?: string;
}) {
  return (
    <div className="flex items-center justify-between gap-2 px-2 pb-1.5 pt-5 text-xs font-medium text-ink-secondary first:pt-1">
      <span className="flex min-w-0 items-center gap-2">
        {tone ? (
          <span
            aria-hidden
            className="h-1.5 w-1.5 shrink-0 rotate-45 rounded-[1px]"
            style={{ background: tone }}
          />
        ) : null}
        <span className="truncate tracking-[0.02em]">{children}</span>
      </span>
      <span className="lab-mono flex shrink-0 items-center gap-1.5 text-[10px] font-normal tracking-normal text-ink-muted">
        {hint ? <span>{hint}</span> : null}
        {typeof count === 'number' ? (
          <span
            className="nums"
            style={tone ? { color: `color-mix(in oklch, ${tone} 50%, var(--ink-muted))` } : undefined}
          >
            {count}
          </span>
        ) : null}
      </span>
    </div>
  );
}

function TreeError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const copy = getApiErrorCopy(error);
  return (
    <ErrorState
      className="mx-1 mt-4"
      variant="inline"
      title="资料树加载失败"
      reason={copy.reason}
      hint={copy.hint}
      code={error instanceof ApiCallError ? error.code : undefined}
      onRetry={onRetry}
      retryable={error instanceof ApiCallError ? error.retryable : true}
    />
  );
}

function TreeSkeleton() {
  return (
    <div className="space-y-2 px-1 pt-2">
      {[0, 1, 2].map((index) => (
        <Skeleton key={index} variant="table-row" />
      ))}
    </div>
  );
}

function buildNodes(
  base: string,
  papers: Paper[] | undefined,
  datasets: Dataset[] | undefined,
  analyses: AnalysisResult[] | undefined,
  reviewDatasetIds: ReadonlySet<string>,
): { papers: ResourceNode[]; datasets: ResourceNode[]; analyses: ResourceNode[] } {
  return {
    papers: (papers ?? []).map((paper) => ({
      kind: 'paper',
      id: paper.id,
      title: paper.title ?? '未命名论文',
      path: `${base}/paper/${paper.id}`,
      icon: FileText,
      status:
        paper.processing_status === 'failed'
          ? 'failed'
          : paper.processing_status === 'queued' || paper.processing_status === 'processing'
            ? 'loading'
            : paper.processing_status === 'partial'
              ? 'review'
              : undefined,
      statusHint:
        paper.processing_status === 'failed'
          ? (paper.error?.message ?? '解析失败，可打开查看原因')
          : paper.processing_status === 'queued' || paper.processing_status === 'processing'
            ? '正在解析正文'
            : paper.processing_status === 'partial'
              ? '正文部分解析，可打开查看提示'
              : undefined,
    })),
    datasets: (datasets ?? []).map((dataset) => {
      const review = reviewDatasetIds.has(dataset.id);
      return {
        kind: 'dataset',
        id: dataset.id,
        title: dataset.file_name,
        path: `${base}/data/${dataset.id}`,
        icon: Table2,
        status:
          dataset.processing_status === 'failed'
            ? 'failed'
            : dataset.processing_status === 'queued' || dataset.processing_status === 'processing'
              ? 'loading'
              : review
                ? 'review'
                : undefined,
        statusHint:
          dataset.processing_status === 'failed'
            ? '数据集解析失败，可移除后重新上传'
            : dataset.processing_status === 'queued' || dataset.processing_status === 'processing'
              ? '正在解析数据集'
              : review
                ? '有变量映射待核对'
                : undefined,
      };
    }),
    analyses: (analyses ?? []).map((analysis) => ({
      kind: 'analysis',
      id: analysis.id,
      title: analysis.title,
      path: `${base}/analysis/${analysis.id}`,
      icon: ChartLine,
    })),
  };
}

interface TreeContentProps extends ResourceTreeProps {
  collapsed: boolean;
  onToggleCollapsed: () => void;
  onNavigate?: () => void;
  drawer?: boolean;
  onCloseDrawer?: () => void;
}

function TreeContent({
  box_id,
  papers,
  datasets,
  analyses,
  reviewDatasetIds = new Set<string>(),
  isLoading,
  error,
  onRetry,
  collapsed,
  onToggleCollapsed,
  onNavigate,
  drawer = false,
  onCloseDrawer,
}: TreeContentProps) {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const renameTab = useWorkspace((state) => state.renameTab);
  const dropTabs = useWorkspace((state) => state.dropTabs);
  const pulseResource = useWorkspace((state) => state.pulseResource);
  const clearPulseResource = useWorkspace((state) => state.clearPulseResource);

  const [renameTarget, setRenameTarget] = useState<RenameTarget | null>(null);
  const [removeTarget, setRemoveTarget] = useState<ResourceNode | null>(null);
  const [importMode, setImportMode] = useState<PaperImportMode | null>(null);
  const [csvOpen, setCsvOpen] = useState(false);
  const [whiteboardOpen, setWhiteboardOpen] = useState(false);
  const [query, setQuery] = useState('');
  const searchRef = useRef<HTMLInputElement>(null);
  const pendingSearchFocus = useRef(false);
  const [searchFocusRequest, setSearchFocusRequest] = useState(0);

  const base = `/box/${box_id}`;

  useEffect(() => {
    setRenameTarget(null);
    setRemoveTarget(null);
    setImportMode(null);
    setCsvOpen(false);
    setWhiteboardOpen(false);
  }, [box_id]);

  const pulseId =
    pulseResource && pulseResource.box_id === box_id ? pulseResource.id : null;

  useEffect(() => {
    if (!pulseId) return;
    if (!(papers ?? []).some((paper) => paper.id === pulseId)) return;
    const timer = window.setTimeout(() => clearPulseResource(box_id, pulseId), 1300);
    return () => window.clearTimeout(timer);
  }, [pulseId, papers, box_id, clearPulseResource]);

  const nodes = buildNodes(base, papers, datasets, analyses, reviewDatasetIds);

  useEffect(() => {
    if (!pendingSearchFocus.current || collapsed) return;
    pendingSearchFocus.current = false;
    searchRef.current?.focus();
  }, [searchFocusRequest, collapsed]);

  useShortcut(
    'mod+k',
    () => {
      if (collapsed && !drawer) {
        pendingSearchFocus.current = true;
        onToggleCollapsed();
        setSearchFocusRequest((value) => value + 1);
        return;
      }
      searchRef.current?.focus();
    },
    { allowInInput: true, enabled: !drawer },
  );

  const needle = query.trim().toLowerCase();
  const matchesQuery = (node: ResourceNode) =>
    !needle ||
    node.title.toLowerCase().includes(needle) ||
    node.id.toLowerCase().includes(needle);
  const visiblePapers = nodes.papers.filter(matchesQuery);
  const visibleDatasets = nodes.datasets.filter(matchesQuery);
  const visibleAnalyses = nodes.analyses.filter(matchesQuery);

  if (collapsed && !drawer) {
    const rail = [
      {
        to: base,
        icon: LayoutDashboard,
        label: '概况',
        count: 0,
        active: pathname === base,
      },
      {
        to: nodes.papers[0]?.path ?? base,
        icon: FileText,
        label: '论文',
        count: nodes.papers.length,
        active: pathname.startsWith(`${base}/paper/`),
      },
      {
        to: nodes.datasets[0]?.path ?? base,
        icon: Table2,
        label: '数据集',
        count: nodes.datasets.length,
        active: pathname.startsWith(`${base}/data/`),
      },
      {
        to: nodes.analyses[0]?.path ?? base,
        icon: ChartLine,
        label: '分析记录',
        count: nodes.analyses.length,
        active: pathname.startsWith(`${base}/analysis/`),
      },
    ];
    return (
      <div className="flex h-full flex-col items-center">
        <div className="flex h-10 w-full items-center justify-center border-b border-border">
          <Tooltip label="展开资料树">
            <button
              type="button"
              onClick={onToggleCollapsed}
              aria-label="展开资料树"
              className="inline-flex h-7 w-7 items-center justify-center rounded-sm text-ink-secondary transition-colors duration-fast ease-standard hover:bg-surface hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
            >
              <PanelLeftOpen className="h-4 w-4" aria-hidden />
            </button>
          </Tooltip>
        </div>
        <div className="flex flex-1 flex-col items-center gap-1 overflow-y-auto py-2">
          {rail.map((item) => {
            const Icon = item.icon;
            return (
              <Tooltip key={item.label} label={item.label}>
                <Link
                  to={item.to}
                  aria-label={item.label}
                  aria-current={item.active ? 'page' : undefined}
                  className={cn(
                    'relative inline-flex h-9 w-9 items-center justify-center rounded-sm transition-colors duration-fast ease-standard',
                    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring',
                    item.active
                      ? 'bg-accent-soft text-accent'
                      : 'text-ink-secondary hover:bg-surface hover:text-ink',
                  )}
                >
                  <Icon className="h-4 w-4" aria-hidden />
                  {item.count > 0 ? (
                    <span className="nums absolute right-0.5 top-0.5 text-[9px] text-ink-muted">
                      {item.count}
                    </span>
                  ) : null}
                </Link>
              </Tooltip>
            );
          })}
          <Tooltip label="盒内笔记">
            <Link
              to={`/box/${box_id}/notes`}
              aria-label="盒内笔记"
              onClick={onNavigate}
              className={cn(
                'inline-flex h-9 w-9 items-center justify-center rounded-sm transition-colors duration-fast ease-standard',
                pathname === `/box/${box_id}/notes`
                  ? 'bg-accent-soft text-accent'
                  : 'text-ink-secondary hover:bg-surface hover:text-ink',
              )}
            >
              <StickyNote className="h-4 w-4" aria-hidden />
            </Link>
          </Tooltip>
        </div>
      </div>
    );
  }

  function requestRename(node: ResourceNode) {
    const field = RENAME_FIELD[node.kind];
    setRenameTarget({ ...node, label: field.label, maxLength: field.maxLength });
  }

  function requestOpen(node: ResourceNode) {
    onNavigate?.();
    navigate(node.path);
  }

  async function handleRename(value: string) {
    if (!renameTarget) return;
    const target = renameTarget;
    let title = value;

    if (target.kind === 'paper') {
      const updated = await services.papers
        .renamePaper(target.id, { title: value })
        .then(unwrap);
      title = updated.title ?? value;
      queryClient.setQueryData(['paper', target.id], updated);
      void queryClient.invalidateQueries({ queryKey: ['papers', box_id] });
    } else if (target.kind === 'dataset') {
      const updated = await services.datasets
        .renameDataset(target.id, { file_name: value })
        .then(unwrap);
      title = updated.file_name;
      queryClient.setQueryData(['dataset', target.id], updated);
      void queryClient.invalidateQueries({ queryKey: ['datasets', box_id] });
    } else {
      const updated = await services.analyses
        .renameAnalysis(target.id, { title: value })
        .then(unwrap);
      title = updated.title;
      queryClient.setQueryData(['analysis', target.id], updated);
      void queryClient.invalidateQueries({ queryKey: ['analyses', box_id] });
    }

    void queryClient.invalidateQueries({ queryKey: ['box', box_id] });
    renameTab(box_id, target.id, title);
    toast('success', '已重命名', title);
  }

  async function handleRemove() {
    if (!removeTarget) return;
    const target = removeTarget;
    const removedIds = [target.id];

    if (target.kind === 'paper') {
      await services.papers.removePaper(target.id).then(unwrap);
      queryClient.removeQueries({ queryKey: ['paper', target.id] });
      void queryClient.invalidateQueries({ queryKey: ['papers', box_id] });
    } else if (target.kind === 'dataset') {
      const dependentAnalyses = (analyses ?? []).filter(
        (analysis) => analysis.dataset_ids.includes(target.id),
      );
      removedIds.push(...dependentAnalyses.map((analysis) => analysis.id));
      await services.datasets.removeDataset(target.id).then(unwrap);
      queryClient.removeQueries({ queryKey: ['dataset', target.id] });
      queryClient.removeQueries({ queryKey: ['mappings', target.id] });
      dependentAnalyses.forEach((analysis) =>
        queryClient.removeQueries({ queryKey: ['analysis', analysis.id] }),
      );
      void queryClient.invalidateQueries({ queryKey: ['datasets', box_id] });
      void queryClient.invalidateQueries({ queryKey: ['analyses', box_id] });
    } else {
      await services.analyses.removeAnalysis(target.id).then(unwrap);
      queryClient.removeQueries({ queryKey: ['analysis', target.id] });
      void queryClient.invalidateQueries({ queryKey: ['analyses', box_id] });
    }

    dropTabs(box_id, removedIds);
    void queryClient.invalidateQueries({ queryKey: ['box', box_id] });

    const segments = pathname.split('/');
    if (removedIds.some((id) => segments.includes(id))) {
      navigate(base);
    }

    toast('success', `已移除${KIND_LABEL[target.kind]}`, target.title);
  }

  const removeDescription =
    removeTarget?.kind === 'paper'
      ? '这篇论文及其译文、证据与实验信息会一并移除，且无法撤销。'
      : removeTarget?.kind === 'dataset'
        ? '这个数据集及其变量映射、可比性结论和依赖的分析记录会一并移除，且无法撤销。'
        : '这条分析记录会从盒子里移除，且无法撤销。';

  return (
    <div className="flex h-full flex-col">
      <div className="flex h-11 shrink-0 items-center gap-2 border-b border-border px-2.5">
        <span className="lab-kicker pl-0.5">Index / 资料</span>
        <span className="ml-auto flex items-center">
          <ImportMenu onSelect={setImportMode} onSelectCsv={() => setCsvOpen(true)} />
          {drawer ? (
            <button
              type="button"
              onClick={onCloseDrawer}
              aria-label="关闭资料树"
              className="inline-flex h-7 w-7 items-center justify-center rounded-sm text-ink-secondary transition-colors duration-fast ease-out hover:bg-paper-3 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
            >
              <X className="h-4 w-4" aria-hidden />
            </button>
          ) : (
            <Tooltip label="折叠资料树">
              <button
                type="button"
                onClick={onToggleCollapsed}
                aria-label="折叠资料树"
                className="inline-flex h-7 w-7 items-center justify-center rounded-sm text-ink-secondary transition-colors duration-fast ease-out hover:bg-paper-3 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
              >
                <PanelLeftClose className="h-4 w-4" aria-hidden />
              </button>
            </Tooltip>
          )}
        </span>
      </div>

      <div className="border-b border-border px-2 py-1.5">
        <label className="flex items-center gap-1.5 rounded-sm border border-border bg-surface px-2 transition-colors duration-fast ease-standard focus-within:border-accent focus-within:ring-2 focus-within:ring-accent-ring">
          <Search className="h-3 w-3 shrink-0 text-ink-muted" aria-hidden />
          <input
            ref={searchRef}
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="搜索资料"
            aria-label="搜索盒内资料"
            className="h-7 min-w-0 flex-1 bg-transparent text-xs text-ink outline-none placeholder:text-ink-muted"
          />
          <kbd
            aria-hidden
            className="shrink-0 rounded-sm border border-border px-1 text-[10px] text-ink-muted"
          >
            ⌘K
          </kbd>
        </label>
      </div>

      <nav aria-label="盒内资料" className="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
        <AnimatePresence mode="wait" initial={false}>
          <motion.div
            key={box_id}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: DURATION.fast, ease: EASE_STANDARD }}
          >
            {error ? <TreeError error={error} onRetry={onRetry} /> : null}
            {!error && isLoading ? <TreeSkeleton /> : null}

            {!error && !isLoading ? (
              <>
                <SectionLabel>概况</SectionLabel>
                <Link
                  to={base}
                  onClick={onNavigate}
                  aria-current={pathname === base ? 'page' : undefined}
                  className={cn(
                    'relative flex items-center gap-2 py-1.5 pl-2 pr-1 text-[13px] transition-colors duration-fast ease-out',
                    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent-ring',
                    pathname === base
                      ? 'text-ink'
                      : 'text-ink-secondary hover:bg-paper-3 hover:text-ink',
                  )}
                >
                  {pathname === base ? (
                    <span
                      className="absolute inset-y-1 left-0 w-0.5 rounded-full bg-accent"
                      aria-hidden
                    />
                  ) : null}
                  <LayoutDashboard className="h-3.5 w-3.5 shrink-0" aria-hidden />
                  <span className="min-w-0 flex-1 truncate">盒子概览</span>
                </Link>

                <SectionLabel count={visiblePapers.length} tone="var(--spectrum-1)">论文</SectionLabel>
                {visiblePapers.length > 0 ? (
                  visiblePapers.map((node) => (
                    <TreeNode
                      key={node.id}
                      node={node}
                      active={pathname === node.path}
                      pulse={pulseId === node.id}
                      onNavigate={onNavigate}
                      onOpen={() => requestOpen(node)}
                      onRename={() => requestRename(node)}
                      onRemove={() => setRemoveTarget(node)}
                    />
                  ))
                ) : (
                  <p className="px-2 py-1.5 text-xs text-ink-muted">
                    {needle ? '无匹配论文' : '暂无论文'}
                  </p>
                )}

                <SectionLabel count={visibleDatasets.length} tone="var(--spectrum-2)">数据集</SectionLabel>
                {visibleDatasets.length > 0 ? (
                  visibleDatasets.map((node) => (
                    <TreeNode
                      key={node.id}
                      node={node}
                      active={pathname === node.path}
                      onNavigate={onNavigate}
                      onOpen={() => requestOpen(node)}
                      onRename={() => requestRename(node)}
                      onRemove={() => setRemoveTarget(node)}
                    />
                  ))
                ) : (
                  <p className="px-2 py-1.5 text-xs text-ink-muted">
                    {needle ? '无匹配数据集' : '暂无数据集'}
                  </p>
                )}

                <SectionLabel count={visibleAnalyses.length} tone="var(--spectrum-4)">分析记录</SectionLabel>
                {visibleAnalyses.length > 0 ? (
                  visibleAnalyses.map((node) => (
                    <TreeNode
                      key={node.id}
                      node={node}
                      active={pathname === node.path}
                      onNavigate={onNavigate}
                      onOpen={() => requestOpen(node)}
                      onRename={() => requestRename(node)}
                      onRemove={() => setRemoveTarget(node)}
                    />
                  ))
                ) : (
                  <p className="px-2 py-1.5 text-xs text-ink-muted">
                    {needle ? '无匹配分析记录' : '暂无分析记录'}
                  </p>
                )}

                <SectionLabel tone="var(--spectrum-5)" hint="笔记">
                  笔记
                </SectionLabel>
                <Link
                  to={`/box/${box_id}/notes`}
                  onClick={onNavigate}
                  className="flex items-center gap-2 px-2 py-1.5 text-sm text-ink-secondary transition-colors duration-fast ease-standard hover:text-ink"
                >
                  <StickyNote className="h-3.5 w-3.5 shrink-0" aria-hidden />
                  <span className="truncate">打开笔记页</span>
                </Link>

                <SectionLabel tone="var(--spectrum-3)" hint="画布">白板</SectionLabel>
                <button
                  type="button"
                  onClick={() => setWhiteboardOpen(true)}
                  className={cn(
                    'group relative flex w-full items-center gap-2 py-1.5 pl-2 pr-1 text-left text-[13px] transition-colors duration-fast ease-out',
                    'text-ink-secondary hover:bg-paper-3 hover:text-ink',
                    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent-ring',
                  )}
                >
                  <Network className="h-3.5 w-3.5 shrink-0" aria-hidden />
                  <span className="min-w-0 flex-1 truncate">文献关系白板</span>
                  <Maximize2
                    className="h-3.5 w-3.5 shrink-0 text-ink-muted transition-colors duration-fast ease-out group-hover:text-ink-secondary"
                    aria-hidden
                  />
                </button>
              </>
            ) : null}
          </motion.div>
        </AnimatePresence>
      </nav>

      <ImportPaperDialog
        box_id={box_id}
        open={importMode !== null}
        initialMode={importMode ?? 'text'}
        onOpenChange={(open) => {
          if (!open) setImportMode(null);
        }}
      />

      <DatasetUploadDialog
        box_id={box_id}
        open={csvOpen}
        onOpenChange={setCsvOpen}
      />

      <WhiteboardDialog
        key={box_id}
        box_id={box_id}
        papers={papers}
        open={whiteboardOpen}
        onOpenChange={setWhiteboardOpen}
      />

      <RenameDialog
        open={Boolean(renameTarget)}
        onOpenChange={(open) => {
          if (!open) setRenameTarget(null);
        }}
        title={`重命名${renameTarget ? KIND_LABEL[renameTarget.kind] : ''}`}
        label={renameTarget?.label ?? '名称'}
        initialValue={renameTarget?.title ?? ''}
        maxLength={renameTarget?.maxLength}
        onSubmit={handleRename}
      />

      <ConfirmDialog
        open={Boolean(removeTarget)}
        onOpenChange={(open) => {
          if (!open) setRemoveTarget(null);
        }}
        title={`移除${removeTarget ? KIND_LABEL[removeTarget.kind] : ''}？`}
        description={
          <>
            <span className="block font-medium text-ink">{removeTarget?.title}</span>
            <span className="mt-1 block">{removeDescription}</span>
          </>
        }
        confirmLabel="移除"
        destructive
        onConfirm={handleRemove}
      />
    </div>
  );
}

export function ResourceTree(props: ResourceTreeProps) {
  const collapsed = useWorkspace((state) => state.sidebarCollapsed);
  const setSidebarCollapsed = useWorkspace((state) => state.setSidebarCollapsed);
  const drawerOpen = useWorkspace((state) => state.treeDrawerOpen);
  const setDrawerOpen = useWorkspace((state) => state.setTreeDrawerOpen);
  const isDesktop = useIsDesktop();
  const drawerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (isDesktop) setDrawerOpen(false);
  }, [isDesktop, setDrawerOpen]);

  useFocusTrap(drawerOpen && !isDesktop, drawerRef, () => setDrawerOpen(false));

  useShortcut(
    'mod+k',
    () => {
      setDrawerOpen(true);
      window.requestAnimationFrame(() => {
        window.requestAnimationFrame(() => {
          document
            .querySelector<HTMLElement>(
              '[role="dialog"] input[aria-label="搜索盒内资料"]',
            )
            ?.focus();
        });
      });
    },
    { allowInInput: true, enabled: !isDesktop },
  );

  return (
    <>
      <motion.aside
        initial={false}
        animate={{ width: collapsed ? 56 : 280 }}
        transition={{ duration: DURATION.base, ease: EASE_STANDARD }}
        className="hidden h-full shrink-0 overflow-hidden border-r border-border bg-bg lg:block"
      >
        <TreeContent
          {...props}
          collapsed={collapsed}
          onToggleCollapsed={() => setSidebarCollapsed(!collapsed)}
        />
      </motion.aside>

      <AnimatePresence>
        {drawerOpen && !isDesktop ? (
          <motion.div
            key="tree-drawer"
            className="absolute inset-0 z-40 lg:hidden"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: DURATION.fast }}
          >
            <div
              className="absolute inset-0 bg-overlay"
              onClick={() => setDrawerOpen(false)}
              aria-hidden
            />
            <motion.div
              ref={drawerRef}
              role="dialog"
              aria-modal="true"
              aria-label="资料树"
              tabIndex={-1}
              initial={{ x: '-100%' }}
              animate={{ x: 0 }}
              exit={{ x: '-100%' }}
              transition={{ duration: DURATION.base, ease: EASE_STANDARD }}
              className="absolute inset-y-0 left-0 w-[280px] max-w-[86vw] border-r border-border bg-bg shadow-md"
            >
              <TreeContent
                {...props}
                collapsed={false}
                onToggleCollapsed={() => undefined}
                drawer
                onCloseDrawer={() => setDrawerOpen(false)}
                onNavigate={() => setDrawerOpen(false)}
              />
            </motion.div>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </>
  );
}