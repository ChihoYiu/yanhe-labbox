import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { X } from 'lucide-react';
import type { Dataset, Paper } from '@/contracts/domain';
import { useWorkspace, type WorkspaceTab } from '@/stores/workspace';
import { useShortcut } from '@/hooks/use-shortcuts';
import { cn } from '@/lib/utils';

const EMPTY_TABS: WorkspaceTab[] = [];

type TabStatus = 'loading' | 'failed' | 'review';

const STATUS_LABEL: Record<TabStatus, string> = {
  loading: '加载中',
  failed: '加载失败',
  review: '待核对',
};

interface WorkspaceTabsProps {
  box_id: string;
  papers?: Paper[];
  datasets?: Dataset[];
  reviewDatasetIds?: ReadonlySet<string>;
}

function tabStatusOf(
  tab: WorkspaceTab,
  papers: Paper[] | undefined,
  datasets: Dataset[] | undefined,
  reviewDatasetIds: ReadonlySet<string>,
): TabStatus | undefined {
  if (tab.kind === 'paper') {
    const paper = papers?.find((item) => item.id === tab.id);
    if (paper?.processing_status === 'failed') return 'failed';
    if (paper?.processing_status === 'queued' || paper?.processing_status === 'processing') {
      return 'loading';
    }
    if (paper?.processing_status === 'partial') return 'review';
    return undefined;
  }

  if (tab.kind === 'dataset') {
    const dataset = datasets?.find((item) => item.id === tab.id);
    if (dataset?.processing_status === 'failed') return 'failed';
    if (dataset?.processing_status === 'queued' || dataset?.processing_status === 'processing') {
      return 'loading';
    }
    if (reviewDatasetIds.has(tab.id)) return 'review';
    return undefined;
  }

  return undefined;
}

function TabStatusDot({ status }: { status?: TabStatus }) {
  if (!status) return null;
  return (
    <span
      role="img"
      aria-label={STATUS_LABEL[status]}
      title={STATUS_LABEL[status]}
      className={cn(
        'h-1.5 w-1.5 shrink-0 rounded-full',
        status === 'loading' && 'animate-pulse bg-accent',
        status === 'failed' && 'bg-error',
        status === 'review' && 'bg-warn',
      )}
    />
  );
}

export function WorkspaceTabs({
  box_id,
  papers,
  datasets,
  reviewDatasetIds = new Set<string>(),
}: WorkspaceTabsProps) {
  const tabs = useWorkspace((state) => state.tabsByBox[box_id] ?? EMPTY_TABS);
  const closeTab = useWorkspace((state) => state.closeTab);
  const { pathname } = useLocation();
  const navigate = useNavigate();

  function switchTab(offset: number) {
    if (tabs.length === 0) return;
    const index = tabs.findIndex((tab) => tab.path === pathname);
    const base = index >= 0 ? index : 0;
    const next = tabs[(base + offset + tabs.length) % tabs.length];
    if (next) navigate(next.path);
  }

  useShortcut('[', () => switchTab(-1), { enabled: tabs.length > 1 });
  useShortcut(']', () => switchTab(1), { enabled: tabs.length > 1 });

  const scrollRef = useRef<HTMLDivElement>(null);
  const [edges, setEdges] = useState({ left: false, right: false });

  const updateEdges = useCallback(() => {
    const element = scrollRef.current;
    if (!element) return;
    setEdges({
      left: element.scrollLeft > 2,
      right: element.scrollLeft + element.clientWidth < element.scrollWidth - 2,
    });
  }, []);

  useEffect(() => {
    updateEdges();
    const element = scrollRef.current;
    if (!element) return;
    const observer = new ResizeObserver(updateEdges);
    observer.observe(element);
    return () => observer.disconnect();
  }, [tabs.length, updateEdges]);

  useEffect(() => {
    updateEdges();
  }, [tabs, updateEdges]);

  useEffect(() => {
    const active = scrollRef.current?.querySelector<HTMLElement>(
      '[role="tab"][aria-selected="true"]',
    );
    active?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }, [pathname, tabs]);

  if (tabs.length === 0) return null;

  function handleClose(tab: WorkspaceTab, active: boolean) {
    const index = tabs.findIndex((item) => item.path === tab.path);
    const neighbour = tabs[index + 1] ?? tabs[index - 1];
    closeTab(box_id, tab.path);
    if (active) {
      navigate(neighbour?.path ?? `/box/${box_id}`);
    }
  }

  return (
    <div className="relative shrink-0 border-b border-border bg-bg">
      <div
        ref={scrollRef}
        role="tablist"
        aria-label="已打开资料"
        onScroll={updateEdges}
        className="flex h-11 items-stretch overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
      >
        {tabs.map((tab) => {
          const active = pathname === tab.path;
          const status = tabStatusOf(tab, papers, datasets, reviewDatasetIds);
          return (
            <div
              key={tab.path}
              role="presentation"
              className={cn(
                'group relative flex shrink-0 items-stretch border-r border-border',
                active && 'bg-surface',
              )}
            >
              <Link
                to={tab.path}
                role="tab"
                aria-selected={active}
                className={cn(
                  'flex max-w-[240px] items-center gap-2 py-2 pl-3 pr-1.5 text-[11px] transition-colors duration-fast ease-out',
                  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent-ring',
                  active ? 'text-ink' : 'text-ink-secondary hover:text-ink',
                )}
              >
                <TabStatusDot status={status} />
                <span className="truncate" title={tab.title}>
                  {tab.title}
                </span>
              </Link>
              <button
                type="button"
                aria-label={`关闭 ${tab.title}`}
                onClick={() => handleClose(tab, active)}
                className={cn(
                  'my-2 mr-1.5 inline-flex h-5 w-5 items-center justify-center rounded-sm text-ink-muted transition-colors duration-fast ease-out',
                  'hover:bg-paper-3 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring',
                  active
                    ? 'opacity-100'
                    : 'opacity-0 group-hover:opacity-100 group-focus-within:opacity-100',
                )}
              >
                <X className="h-3 w-3" aria-hidden />
              </button>
              {active ? (
                <span
                  className="lab-spectrum-line absolute inset-x-0 bottom-0 h-0.5"
                  aria-hidden
                />
              ) : null}
            </div>
          );
        })}
      </div>

      {edges.left ? (
        <div
          className="pointer-events-none absolute inset-y-0 left-0 w-6 bg-gradient-to-r from-bg to-transparent"
          aria-hidden
        />
      ) : null}
      {edges.right ? (
        <div
          className="pointer-events-none absolute inset-y-0 right-0 w-6 bg-gradient-to-l from-bg to-transparent"
          aria-hidden
        />
      ) : null}
    </div>
  );
}