import { useMemo } from 'react';
import { Link, useMatches } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ChevronRight, Menu, Sparkles } from 'lucide-react';
import { services } from '@/services';
import { unwrap } from '@/lib/errors';
import { env, isMockDataSource } from '@/config/env';
import { useWorkspace } from '@/stores/workspace';
import { useDemoMode } from '@/hooks/use-demo-mode';
import { cn } from '@/lib/utils';
import { ThemeToggle } from '@/components/layout/theme-toggle';
import { UserMenu } from '@/components/layout/user-menu';
import { Button } from '@/components/ui/button';

interface WorkspaceParams {
  box_id?: string;
  paper_id?: string;
  dataset_id?: string;
  analysis_id?: string;
}

const RESOURCE_LABEL = {
  paper: '论文',
  dataset: '数据集',
  analysis: '分析',
} as const;

export function AppHeader() {
  const matches = useMatches();
  const treeDrawerOpen = useWorkspace((state) => state.treeDrawerOpen);
  const setTreeDrawerOpen = useWorkspace((state) => state.setTreeDrawerOpen);
  const agentDrawerOpen = useWorkspace((state) => state.agentDrawerOpen);
  const setAgentDrawerOpen = useWorkspace((state) => state.setAgentDrawerOpen);
  const demoMode = useDemoMode();

  const params = useMemo<WorkspaceParams>(() => {
    const hit = [...matches]
      .reverse()
      .find((match) => (match.params as WorkspaceParams).box_id);
    return (hit?.params ?? {}) as WorkspaceParams;
  }, [matches]);

  const { box_id, paper_id, dataset_id, analysis_id } = params;

  const boxQuery = useQuery({
    queryKey: ['box', box_id],
    queryFn: ({ signal }) => services.boxes.getBox(box_id as string, { signal }).then(unwrap),
    enabled: Boolean(box_id),
  });

  const tabs = useWorkspace((state) =>
    box_id ? state.tabsByBox[box_id] : undefined,
  );

  const resource = paper_id
    ? { kind: 'paper' as const, id: paper_id }
    : dataset_id
      ? { kind: 'dataset' as const, id: dataset_id }
      : analysis_id
        ? { kind: 'analysis' as const, id: analysis_id }
        : null;

  const tab = resource
    ? tabs?.find((item) => item.kind === resource.kind && item.id === resource.id)
    : undefined;

  return (
    <header className="relative flex h-16 shrink-0 items-center gap-3 border-b border-border bg-bg px-3 sm:px-5">
      <span
        className="lab-spectrum-line absolute inset-x-0 bottom-0 h-px opacity-80"
        aria-hidden
      />
      <Link
        to="/"
        className="group inline-flex shrink-0 items-center gap-2.5 rounded-sm py-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
      >
        <span className="flex h-6 w-6 items-center justify-center border border-border bg-surface">
          <span
            className="grid h-3 w-3 grid-cols-2 grid-rows-2 gap-px transition-transform duration-500 ease-out group-hover:rotate-45"
            aria-hidden
          >
            <span className="bg-[var(--spectrum-1)]" />
            <span className="bg-[var(--spectrum-2)]" />
            <span className="bg-[var(--spectrum-3)]" />
            <span className="bg-[var(--spectrum-4)]" />
          </span>
        </span>
        <span className="flex items-baseline gap-2">
          <span className="font-serif text-xl tracking-tight text-ink group-hover:text-accent-ink">
            研盒
          </span>
          <span className="lab-mono hidden text-[9px] uppercase tracking-[0.2em] text-ink-muted sm:inline">
            LabBox
          </span>
        </span>
      </Link>

      {box_id ? (
        <span className="hidden h-5 w-px shrink-0 bg-border sm:block" aria-hidden />
      ) : null}

      {box_id ? (
        <nav
          aria-label="面包屑"
          className="lab-mono flex min-w-0 flex-1 items-center gap-1.5 text-[10px] uppercase tracking-[0.12em]"
        >
          <Link
            to="/"
            className="hidden shrink-0 rounded-sm px-1 py-0.5 text-ink-muted transition-colors duration-fast ease-out hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring lg:inline"
          >
            Index
          </Link>
          <ChevronRight className="hidden h-3 w-3 shrink-0 text-border lg:block" aria-hidden />
          <Link
            to={`/box/${box_id}`}
            className="truncate rounded-sm px-1 py-0.5 text-ink-secondary transition-colors duration-fast ease-out hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
          >
            {boxQuery.data?.name ?? '课题盒子'}
          </Link>
          {resource ? (
            <>
              <ChevronRight className="h-3 w-3 shrink-0 text-border" aria-hidden />
              <span
                aria-current="page"
                className="truncate text-ink"
                title={tab?.title}
              >
                {tab?.title ?? RESOURCE_LABEL[resource.kind]}
              </span>
            </>
          ) : null}
        </nav>
      ) : (
        <nav
          aria-label="主导航"
          className="hidden min-w-0 flex-1 items-center gap-6 sm:flex sm:border-l sm:border-border sm:pl-5"
        >
          {[
            { to: '/#projects', label: '我的课题盒子' },
            { to: '/#method', label: '研究方法' },
          ].map((item) => (
            <Link
              key={item.to}
              to={item.to}
              className="group/nav relative py-1 text-[12px] tracking-[0.02em] text-ink-secondary transition-colors duration-fast ease-out hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
            >
              {item.label}
              <span
                className="lab-spectrum-line absolute inset-x-0 -bottom-0.5 h-px origin-left scale-x-0 transition-transform duration-base ease-out group-hover/nav:scale-x-100"
                aria-hidden
              />
            </Link>
          ))}
        </nav>
      )}

      <div className="flex shrink-0 items-center gap-0.5">
        <button
          type="button"
          onClick={() => {
            setAgentDrawerOpen(false);
            setTreeDrawerOpen(!treeDrawerOpen);
          }}
          aria-label={treeDrawerOpen ? '关闭资料树' : '打开资料树'}
          aria-expanded={treeDrawerOpen}
          className="inline-flex h-9 w-9 items-center justify-center rounded-sm text-ink-secondary transition-colors duration-fast ease-out hover:bg-paper-3 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring lg:hidden"
        >
          <Menu className="h-4 w-4" aria-hidden />
        </button>

        {demoMode ? null : (
          <span
            title={`当前数据源：${env.VITE_DATA_SOURCE}`}
            className="lab-mono hidden items-center gap-1.5 border border-border px-2 py-1 text-[9px] uppercase tracking-[0.12em] text-ink-secondary sm:inline-flex"
          >
            <span
              className={cn(
                'h-1.5 w-1.5',
                isMockDataSource ? 'bg-success' : 'bg-accent',
              )}
              aria-hidden
            />
            {env.VITE_DATA_SOURCE}
          </span>
        )}

        <ThemeToggle />

        <Button
          variant="ghost"
          size="icon"
          onClick={() => {
            setTreeDrawerOpen(false);
            setAgentDrawerOpen(!agentDrawerOpen);
          }}
          aria-label={agentDrawerOpen ? '关闭 Agent 面板' : '打开 Agent 面板'}
          aria-expanded={agentDrawerOpen}
          aria-pressed={agentDrawerOpen}
          className="xl:hidden"
        >
          <Sparkles className="h-4 w-4" aria-hidden />
        </Button>

        <UserMenu />
      </div>
    </header>
  );
}
