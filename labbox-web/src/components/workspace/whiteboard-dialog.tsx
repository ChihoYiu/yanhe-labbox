import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from 'react';
import { createPortal } from 'react-dom';
import { useEdgesState, useNodesState, type Connection, type Edge } from '@xyflow/react';
import { Network, Pencil, Plus, Trash2, X } from 'lucide-react';
import type { Paper } from '@/contracts/domain';
import { services } from '@/services';
import { Button } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { useFocusTrap } from '@/hooks/use-focus-trap';
import { useIsDesktop } from '@/hooks/use-media-query';
import { useTheme } from '@/hooks/use-theme';
import { cn } from '@/lib/utils';
import {
  DIRECTIONS,
  RELATIONS,
  colorForTone,
  loadBoard,
  makePaperNode,
  makePaperNodeFromPaper,
  makeRelationEdge,
  removeNodeEdges,
  saveBoard,
  type PaperNode,
  type Relation,
} from '@/lib/whiteboard';
import { WhiteboardCanvas } from './whiteboard-canvas';

interface WhiteboardDialogProps {
  box_id: string;
  papers?: Paper[];
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

const FIELD_CLASS =
  'w-full rounded-sm border border-border bg-surface px-2.5 text-sm text-ink placeholder:text-ink-muted transition-colors duration-fast ease-standard hover:border-ink-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent-ring';

export function WhiteboardDialog({ box_id, papers = [], open, onOpenChange }: WhiteboardDialogProps) {
  const [mounted, setMounted] = useState(false);
  const panelRef = useRef<HTMLDivElement>(null);
  const titleRef = useRef<HTMLInputElement>(null);
  const theme = useTheme((state) => state.theme);
  const isDesktop = useIsDesktop();
  const fieldId = useId();

  const [initial] = useState(() => loadBoard(box_id));
  const [nodes, setNodes, onNodesChange] = useNodesState<PaperNode>(initial.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(initial.edges);
  const versionRef = useRef(0);
  const remoteRef = useRef(false);
  const hydratingRef = useRef(false);
  const dirtyRef = useRef(false);
  const loadedRef = useRef(false);
  const skipSaveRef = useRef(false);

  const [title, setTitle] = useState('');
  const [author, setAuthor] = useState('');
  const [year, setYear] = useState(() => new Date().getFullYear());
  const [summary, setSummary] = useState('');
  const [tone, setTone] = useState(1);
  const [relation, setRelation] = useState<Relation>('引用');
  const [error, setError] = useState<string | null>(null);
  const [clearOpen, setClearOpen] = useState(false);
  const [linkHint, setLinkHint] = useState<string | null>(null);
  const [editingNodeId, setEditingNodeId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<PaperNode | null>(null);
  const [mobilePanelOpen, setMobilePanelOpen] = useState(false);
  const connectedRef = useRef(false);

  const close = useCallback(() => onOpenChange(false), [onOpenChange]);
  useFocusTrap(open && mounted, panelRef, close);

  useEffect(() => {
    if (open) setMounted(true);
  }, [open]);

  useEffect(() => {
    if (!open) setMobilePanelOpen(false);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = previous;
    };
  }, [open]);

  useEffect(() => {
    if (!open || !mounted || !isDesktop) return;
    const timer = window.setTimeout(() => titleRef.current?.focus(), 60);
    return () => window.clearTimeout(timer);
  }, [open, mounted, isDesktop]);

  useEffect(() => {
    if (!open || !mounted) return;
    let cancelled = false;
    let timer = 0;

    const applyRemote = (board: { version: number; nodes: PaperNode[]; edges: Edge[] }) => {
      hydratingRef.current = true;
      skipSaveRef.current = true;
      setNodes(board.nodes);
      setEdges(
        board.edges.map((edge) => ({
          ...edge,
          type: 'routed',
          sourceHandle: edge.sourceHandle ?? 'source',
          targetHandle: edge.targetHandle ?? 'target',
        })),
      );
      versionRef.current = board.version;
      window.requestAnimationFrame(() => {
        hydratingRef.current = false;
      });
    };

    const load = async () => {
      const response = await services.whiteboards.get(box_id);
      if (cancelled) return;
      loadedRef.current = true;
      if (response.ok) {
        remoteRef.current = true;
        applyRemote(response.data);
      } else {
        remoteRef.current = false;
      }
    };

    void load();
    timer = window.setInterval(async () => {
      if (cancelled || !remoteRef.current || dirtyRef.current) return;
      const response = await services.whiteboards.get(box_id);
      if (cancelled || !response.ok) return;
      if (response.data.version > versionRef.current) applyRemote(response.data);
    }, 5000);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [box_id, mounted, open, setEdges, setNodes]);

  useEffect(() => {
    if (!mounted) return;
    if (!loadedRef.current || hydratingRef.current || skipSaveRef.current) {
      skipSaveRef.current = false;
      return;
    }
    dirtyRef.current = true;
    const timer = window.setTimeout(async () => {
      saveBoard(box_id, nodes, edges);
      if (!remoteRef.current) return;
      const response = await services.whiteboards.save(box_id, {
        nodes,
        edges,
        base_version: versionRef.current,
      });
      if (response.ok) {
        versionRef.current = response.data.version;
        dirtyRef.current = false;
      } else if (response.error.code === 'WHITEBOARD_VERSION_CONFLICT') {
        const latest = await services.whiteboards.get(box_id);
        if (latest.ok) {
          hydratingRef.current = true;
          skipSaveRef.current = true;
          setNodes(latest.data.nodes);
          setEdges(latest.data.edges);
          versionRef.current = latest.data.version;
          window.requestAnimationFrame(() => {
            hydratingRef.current = false;
            dirtyRef.current = false;
          });
        }
      }
    }, 350);
    return () => window.clearTimeout(timer);
  }, [box_id, nodes, edges, mounted, setEdges, setNodes]);

  const latest = useRef({ nodes, edges });
  latest.current = { nodes, edges };
  useEffect(
    () => () => {
      saveBoard(box_id, latest.current.nodes, latest.current.edges);
    },
    [box_id],
  );

  const handleConnect = useCallback(
    (connection: Connection) => {
      const { source, target } = connection;
      if (!source || !target) return;
      connectedRef.current = true;
      setLinkHint(null);
      setEdges((current) => {
        const next = makeRelationEdge(source, target, relation, current, {
          sourceHandle: connection.sourceHandle,
          targetHandle: connection.targetHandle,
        });
        return next ? [...current, next] : current;
      });
    },
    [relation, setEdges],
  );

  const handleNodesDelete = useCallback(
    (deleted: PaperNode[]) => {
      setEdges((current) => removeNodeEdges(current, deleted.map((node) => node.id)));
    },
    [setEdges],
  );

  const addPaperToBoard = useCallback(
    (paper: Paper, position?: { x: number; y: number }) => {
      setNodes((current) => {
        if (current.some((node) => node.data.paper_id === paper.id)) return current;
        const node = makePaperNodeFromPaper(paper, current.length);
        return [...current, position ? { ...node, position } : node];
      });
    },
    [setNodes],
  );

  const dropPaper = useCallback(
    (paperId: string, position: { x: number; y: number }) => {
      const paper = papers.find((item) => item.id === paperId);
      if (paper) addPaperToBoard(paper, position);
    },
    [addPaperToBoard, papers],
  );

  const selectedNodes = nodes.filter((node) => node.selected);
  const singleSelected = selectedNodes.length === 1 ? selectedNodes[0] : null;

  function beginEdit(node: PaperNode) {
    setEditingNodeId(node.id);
    setTitle(node.data.title || node.data.label);
    setAuthor(node.data.author);
    setYear(node.data.year || new Date().getFullYear());
    setSummary(node.data.summary);
    setTone(node.data.tone);
    setError(null);
    titleRef.current?.focus();
  }

  function cancelEdit() {
    setEditingNodeId(null);
    setTitle('');
    setAuthor('');
    setYear(new Date().getFullYear());
    setSummary('');
    setTone(1);
    setError(null);
  }

  function deleteNode(node: PaperNode) {
    setNodes((current) => current.filter((item) => item.id !== node.id));
    setEdges((current) => removeNodeEdges(current, [node.id]));
    if (editingNodeId === node.id) cancelEdit();
    setDeleteTarget(null);
  }

  function connectSelected() {
    if (selectedNodes.length !== 2) return;
    const [source, target] = selectedNodes;
    connectedRef.current = true;
    setLinkHint(null);
    setEdges((current) => {
      const next = makeRelationEdge(source.id, target.id, relation, current, {
        sourceHandle: 'source',
        targetHandle: 'target',
      });
      return next ? [...current, next] : current;
    });
  }

  if (!mounted) return null;

  const direction = DIRECTIONS.find((item) => item.tone === tone) ?? DIRECTIONS[0];

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const clean = title.trim();
    if (!clean) {
      setError('标题不能为空。');
      titleRef.current?.focus();
      return;
    }
    if (!Number.isInteger(year) || year < 1900 || year > 2100) {
      setError('年份需在 1900 到 2100 之间。');
      return;
    }
    setError(null);
    if (editingNodeId) {
      setNodes((current) =>
        current.map((node) =>
          node.id === editingNodeId
            ? {
                ...node,
                data: {
                  ...node.data,
                  label: clean,
                  title: clean,
                  author: author.trim(),
                  year,
                  summary: summary.trim(),
                  direction: direction.label,
                  tone: direction.tone,
                  color: colorForTone(direction.tone),
                },
              }
            : node,
        ),
      );
      cancelEdit();
      return;
    }
    const node = makePaperNode(
      { title: clean, author: author.trim(), year, summary: summary.trim(), direction },
      nodes.length,
    );
    setNodes((current) => [...current, node]);
    setTitle('');
    setSummary('');
    titleRef.current?.focus();
  }

  return createPortal(
    <div className={cn('fixed inset-0 z-50', open ? '' : 'hidden')}>
      <div className="absolute inset-0 bg-overlay backdrop-blur-sm" onClick={close} aria-hidden />

      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label="文献关系白板"
        tabIndex={-1}
        className="absolute left-1/2 top-1/2 flex h-[min(86vh,880px)] w-[min(1400px,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-xl border border-border bg-surface shadow-md focus:outline-none"
      >
        <header className="flex h-12 shrink-0 items-center gap-2.5 border-b border-border px-4">
          <span
            className="flex h-7 w-7 items-center justify-center rounded-sm"
            style={{
              background: 'color-mix(in oklch, var(--spectrum-3) 16%, transparent)',
              color: 'var(--spectrum-3)',
            }}
          >
            <Network className="h-4 w-4" aria-hidden />
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium text-ink">文献关系白板</p>
            <p className="lab-mono truncate text-[10px] text-ink-muted">共享画布 · 5 秒同步</p>
          </div>
          <Button
            variant="ghost"
            size="sm"
            className="h-8 gap-1.5 px-2 text-xs"
            disabled={nodes.length === 0 && edges.length === 0}
            onClick={() => setClearOpen(true)}
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden />
            清空
          </Button>
          <Button variant="ghost" size="icon" className="h-8 w-8" aria-label="关闭白板" onClick={close}>
            <X className="h-4 w-4" aria-hidden />
          </Button>
        </header>

        <div className="relative flex min-h-0 flex-1">
          <aside
            className={cn(
              'w-[300px] shrink-0 overflow-y-auto border-r border-border bg-paper-2 p-4',
              !isDesktop &&
                'absolute inset-y-0 left-0 z-20 w-[min(300px,84vw)] shadow-md transition-transform duration-base ease-out',
              !isDesktop && (mobilePanelOpen ? 'translate-x-0' : '-translate-x-full'),
            )}
          >
            <div className="flex items-center justify-between gap-2">
              <p className="lab-kicker">{editingNodeId ? '编辑文献' : '添加文献'}</p>
              <div className="flex items-center gap-2">
                {editingNodeId ? (
                  <button
                    type="button"
                    onClick={cancelEdit}
                    className="text-[10px] text-ink-muted transition-colors hover:text-ink"
                  >
                    取消编辑
                  </button>
                ) : null}
                {!isDesktop ? (
                  <button
                    type="button"
                    aria-label="关闭资料面板"
                    onClick={() => setMobilePanelOpen(false)}
                    className="inline-flex h-6 w-6 items-center justify-center rounded-sm text-ink-muted hover:bg-surface hover:text-ink"
                  >
                    <X className="h-3.5 w-3.5" aria-hidden />
                  </button>
                ) : null}
              </div>
            </div>

            {singleSelected ? (
              <div className="mt-3 border border-border bg-surface px-2.5 py-2">
                <p className="lab-kicker text-ink-muted">已选中卡片</p>
                <p className="mt-1 truncate text-xs text-ink" title={singleSelected.data.title}>
                  {singleSelected.data.title || singleSelected.data.label}
                </p>
                <div className="mt-2 flex gap-1.5">
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    className="h-7 flex-1 px-2 text-[11px]"
                    onClick={() => beginEdit(singleSelected)}
                  >
                    <Pencil className="h-3 w-3" aria-hidden />
                    编辑
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    className="h-7 flex-1 px-2 text-[11px] text-error"
                    onClick={() => setDeleteTarget(singleSelected)}
                  >
                    <Trash2 className="h-3 w-3" aria-hidden />
                    删除
                  </Button>
                </div>
              </div>
            ) : selectedNodes.length > 1 ? (
              <p className="mt-3 text-[11px] text-ink-muted">已选中 {selectedNodes.length} 张卡片</p>
            ) : null}

            <form onSubmit={handleSubmit} noValidate className="mt-3 space-y-2.5">
              <div>
                <label htmlFor={`${fieldId}-title`} className="text-xs text-ink-secondary">
                  标题
                </label>
                <input
                  ref={titleRef}
                  id={`${fieldId}-title`}
                  value={title}
                  onChange={(event) => {
                    setTitle(event.target.value);
                    if (error) setError(null);
                  }}
                  maxLength={160}
                  placeholder="例如：添加剂工程提升 FA/Cs 稳定性"
                  className={cn(FIELD_CLASS, 'mt-1 h-9')}
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label htmlFor={`${fieldId}-author`} className="text-xs text-ink-secondary">
                    作者
                  </label>
                  <input
                    id={`${fieldId}-author`}
                    value={author}
                    onChange={(event) => setAuthor(event.target.value)}
                    maxLength={80}
                    placeholder="可选"
                    className={cn(FIELD_CLASS, 'mt-1 h-9')}
                  />
                </div>
                <div>
                  <label htmlFor={`${fieldId}-year`} className="text-xs text-ink-secondary">
                    年份
                  </label>
                  <input
                    id={`${fieldId}-year`}
                    type="number"
                    min={1900}
                    max={2100}
                    value={year}
                    onChange={(event) => setYear(Number(event.target.value))}
                    className={cn(FIELD_CLASS, 'mt-1 h-9 nums')}
                  />
                </div>
              </div>
              <div>
                <label htmlFor={`${fieldId}-summary`} className="text-xs text-ink-secondary">
                  摘要
                </label>
                <textarea
                  id={`${fieldId}-summary`}
                  value={summary}
                  onChange={(event) => setSummary(event.target.value)}
                  rows={3}
                  maxLength={400}
                  placeholder="可选，卡片上不展示"
                  className={cn(FIELD_CLASS, 'mt-1 resize-none py-2 leading-relaxed')}
                />
              </div>

              <div role="radiogroup" aria-label="研究方向" className="flex flex-wrap gap-1.5 pt-0.5">
                {DIRECTIONS.map((item) => (
                  <button
                    key={item.tone}
                    type="button"
                    role="radio"
                    aria-checked={tone === item.tone}
                    onClick={() => setTone(item.tone)}
                    className={cn(
                      'inline-flex items-center gap-1.5 rounded-sm border px-2 py-1 text-[11px] transition-colors duration-fast ease-out',
                      tone === item.tone
                        ? 'border-ink-muted bg-surface text-ink'
                        : 'border-transparent text-ink-muted hover:bg-surface hover:text-ink-secondary',
                    )}
                  >
                    <span
                      className="h-1.5 w-1.5 rounded-full"
                      style={{ background: `var(--spectrum-${item.tone})` }}
                      aria-hidden
                    />
                    {item.label}
                  </button>
                ))}
              </div>

              {error ? (
                <p role="alert" className="text-xs text-error">
                  {error}
                </p>
              ) : null}

              <Button type="submit" size="sm" className="w-full">
                {editingNodeId ? (
                  <Pencil className="h-3.5 w-3.5" aria-hidden />
                ) : (
                  <Plus className="h-3.5 w-3.5" aria-hidden />
                )}
                {editingNodeId ? '保存卡片修改' : '添加到白板'}
              </Button>
            </form>

            <div className="mt-5 border-t border-border pt-4">
              <div className="flex items-baseline justify-between gap-2">
                <p className="lab-kicker">盒内论文</p>
                <span className="lab-mono text-[9px] text-ink-muted">拖入画布 / 点击加入</span>
              </div>
              {papers.length === 0 ? (
                <p className="mt-2 text-[11px] leading-relaxed text-ink-muted">
                  盒子里还没有论文；导入论文后会出现在这里。
                </p>
              ) : (
                <ul className="mt-2 space-y-1.5">
                  {papers.map((paper) => {
                    const added = nodes.some((node) => node.data.paper_id === paper.id);
                    return (
                      <li
                        key={paper.id}
                        draggable={!added}
                        onDragStart={(event) => {
                          if (added) return;
                          event.dataTransfer.setData('application/x-labbox-paper', paper.id);
                          event.dataTransfer.effectAllowed = 'copy';
                        }}
                        className={cn(
                          'flex items-center gap-2 border border-border bg-surface px-2 py-1.5',
                          added ? 'opacity-60' : 'cursor-grab active:cursor-grabbing',
                        )}
                      >
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-[11px] text-ink">
                            {paper.title || paper.file_name || '未命名论文'}
                          </span>
                          <span className="lab-mono block text-[9px] uppercase tracking-[0.06em] text-ink-muted">
                            {paper.year ?? '年份未知'} · {paper.processing_status}
                          </span>
                        </span>
                        <button
                          type="button"
                          disabled={added}
                          onClick={() => {
                            addPaperToBoard(paper);
                            if (!isDesktop) setMobilePanelOpen(false);
                          }}
                          className="shrink-0 rounded-sm border border-border px-1.5 py-1 text-[10px] text-ink-secondary transition-colors duration-fast ease-standard hover:border-ink-muted hover:text-ink disabled:opacity-40"
                        >
                          {added ? '已加入' : '加入'}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>

            <div className="mt-5 border-t border-border pt-4">
              <label htmlFor={`${fieldId}-relation`} className="text-xs text-ink-secondary">
                新连线的默认关系
              </label>
              <select
                id={`${fieldId}-relation`}
                value={relation}
                onChange={(event) => setRelation(event.target.value as Relation)}
                className={cn(FIELD_CLASS, 'mt-1 h-9')}
              >
                {RELATIONS.map((item) => (
                  <option key={item} value={item}>
                    {item}
                  </option>
                ))}
              </select>
              <p className="mt-3 text-[11px] leading-relaxed text-ink-muted">
                从节点右侧圆点拖到另一节点左侧圆点即可连线；选中节点或连线后按 Delete 删除。
              </p>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                className="mt-2 w-full"
                disabled={selectedNodes.length !== 2}
                onClick={connectSelected}
              >
                连接选中节点（{selectedNodes.length}/2）
              </Button>
              {linkHint ? (
                <p role="status" aria-live="polite" className="mt-2 text-[11px] leading-relaxed text-warn">
                  {linkHint}
                </p>
              ) : null}
            </div>

            <p className="lab-mono mt-5 text-[10px] text-ink-muted">
              文献 <span className="nums text-ink-secondary">{nodes.length}</span> · 关系{' '}
              <span className="nums text-ink-secondary">{edges.length}</span>
            </p>
          </aside>

          <div className="relative min-h-0 min-w-0 flex-1 bg-paper-3">
            {!isDesktop && mobilePanelOpen ? (
              <button
                type="button"
                aria-label="关闭资料面板"
                className="absolute inset-0 z-10 bg-overlay"
                onClick={() => setMobilePanelOpen(false)}
              />
            ) : null}
            {!isDesktop ? (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                className="absolute left-3 top-3 z-10 shadow-sm"
                onClick={() => setMobilePanelOpen(true)}
              >
                <Plus className="h-3.5 w-3.5" aria-hidden />
                资料 / 添加
              </Button>
            ) : null}
            <WhiteboardCanvas
              nodes={nodes}
              edges={edges}
              colorMode={theme}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onConnect={handleConnect}
              onConnectStart={() => {
                connectedRef.current = false;
                setLinkHint(null);
              }}
              onConnectEnd={() => {
                if (!connectedRef.current) {
                  setLinkHint('连接没有落在目标圆点上，请把线拖到另一张卡片左侧的圆点中心。');
                }
              }}
              onNodesDelete={handleNodesDelete}
              onDropPaper={dropPaper}
              onNodeDoubleClick={beginEdit}
            />
            {nodes.length === 0 ? (
              <div className="pointer-events-none absolute inset-0 grid place-items-center">
                <div className="text-center">
                  <p className="text-sm font-medium text-ink-secondary">还没有文献节点</p>
                  <p className="mt-1 text-xs text-ink-muted">
                    {isDesktop ? '在左侧填写第一篇文献，它会出现在画布上。' : '点左上角“资料 / 添加”，从盒内论文加入。'}
                  </p>
                </div>
              </div>
            ) : null}
          </div>
        </div>
      </div>

      <ConfirmDialog
        open={clearOpen}
        onOpenChange={setClearOpen}
        title="清空白板？"
        description="所有文献节点和连线都会删除，且无法撤销。"
        confirmLabel="清空"
        destructive
        onConfirm={() => {
          setNodes([]);
          setEdges([]);
          cancelEdit();
        }}
      />

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(next) => {
          if (!next) setDeleteTarget(null);
        }}
        title="删除这张卡片？"
        description={
          deleteTarget
            ? `将删除「${deleteTarget.data.title || deleteTarget.data.label}」以及它关联的连线。`
            : ''
        }
        confirmLabel="删除"
        destructive
        onConfirm={() => {
          if (deleteTarget) deleteNode(deleteTarget);
        }}
      />
    </div>,
    document.body,
  );
}