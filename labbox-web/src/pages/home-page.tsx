import { useEffect, useMemo, useState } from 'react';
import Lenis from 'lenis';
import 'lenis/dist/lenis.css';
import { Link, useLocation } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ArrowRight, FolderOpen, Plus } from 'lucide-react';
import { DEMO_BOX_ID, services } from '@/services';
import { ApiCallError, unwrap } from '@/lib/errors';
import { getApiErrorCopy } from '@/lib/api-error-copy';
import { useWorkspace } from '@/stores/workspace';
import { useDemoMode } from '@/hooks/use-demo-mode';
import { usePublicDemo } from '@/hooks/use-public-demo';
import { BoxCard } from '@/components/home/box-card';
import { CreateBoxSheet } from '@/components/home/create-box-sheet';
import {
  CapabilitySection,
  ClosingCta,
  MethodSection,
  StatementBand,
} from '@/components/home/home-sections';
import { PolygonField, useFragmentFit } from '@/components/visual/polygon-field';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { ErrorState } from '@/components/ui/error-state';
import { FadeIn } from '@/components/ui/fade-in';
import { Skeleton } from '@/components/ui/skeleton';

const WORKFLOW = [
  {
    index: '01',
    title: '收拢文献',
    description: '论文、正文与引用进入同一个盒子，先建立可回溯的证据底稿。',
  },
  {
    index: '02',
    title: '对齐条件',
    description: '把实验单位、老化条件与变量映射到同一套标准，避免把相似当成可比。',
  },
  {
    index: '03',
    title: '判断可比',
    description: '逐项检查含义、单位、条件、方法与样本，结论必须说明边界。',
  },
  {
    index: '04',
    title: '形成结论',
    description: '合并拟合或分开分析，每个数字都能回到原文与数据行。',
  },
] as const;

function BoxIndexSkeleton() {
  return (
    <div
      role="status"
      aria-live="polite"
      className="mt-6 grid gap-x-10 sm:grid-cols-2"
    >
      <span className="sr-only">正在加载课题盒子</span>
      {[0, 1, 2, 3].map((index) => (
        <div key={index} className="border-b border-border py-5">
          <Skeleton className="h-3 w-10" />
          <Skeleton className="mt-3 h-6 w-2/3" />
          <Skeleton className="mt-3 h-3 w-full" />
        </div>
      ))}
    </div>
  );
}

export function HomePage() {
  const [createOpen, setCreateOpen] = useState(false);
  const lastOpenedByBox = useWorkspace((state) => state.lastOpenedByBox);
  const demoMode = useDemoMode();
  const publicDemo = usePublicDemo();
  const { hash } = useLocation();
  useFragmentFit();

  useEffect(() => {
    if (!hash) return;
    const target = document.getElementById(hash.slice(1));
    if (!target) return;
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    target.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
  }, [hash]);

  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const main = document.querySelector<HTMLElement>('main');
    if (!main) return;
    const previousBehavior = main.style.scrollBehavior;
    main.style.scrollBehavior = 'auto';
    const lenis = new Lenis({
      wrapper: main,
      content: main,
      duration: 1.15,
      smoothWheel: true,
      wheelMultiplier: 1,
      touchMultiplier: 1.15,
      easing: (t) => 1 - Math.pow(1 - t, 3),
    });
    let raf = 0;
    const loop = (time: number) => {
      lenis.raf(time);
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => {
      cancelAnimationFrame(raf);
      lenis.destroy();
      main.style.scrollBehavior = previousBehavior;
    };
  }, []);

  useEffect(() => {
    const nodes = Array.from(
      document.querySelectorAll<HTMLElement>('[data-page-reveal]'),
    );
    if (nodes.length === 0) return;
    if (typeof IntersectionObserver === 'undefined') {
      nodes.forEach((node) => node.classList.add('is-revealed'));
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          entry.target.classList.add('is-revealed');
          observer.unobserve(entry.target);
        });
      },
      { rootMargin: '0px 0px -10% 0px', threshold: 0.18 },
    );
    nodes.forEach((node) => observer.observe(node));
    return () => observer.disconnect();
  }, []);

  const boxesQuery = useQuery({
    queryKey: ['boxes'],
    queryFn: ({ signal }) => services.boxes.listBoxes({ signal }).then(unwrap),
  });

  const boxes = useMemo(() => {
    const list = boxesQuery.data ?? [];
    return [...list].sort((a, b) => {
      const aTime = new Date(lastOpenedByBox[a.id] ?? a.updated_at).getTime();
      const bTime = new Date(lastOpenedByBox[b.id] ?? b.updated_at).getTime();
      return bTime - aTime;
    });
  }, [boxesQuery.data, lastOpenedByBox]);

  const demoBox = boxesQuery.data?.find((box) => box.id === DEMO_BOX_ID);
  const populatedBoxes = useMemo(
    () =>
      boxes.filter(
        (box) =>
          box.paper_ids.length +
            box.dataset_ids.length +
            box.analysis_ids.length >
          0,
      ),
    [boxes],
  );
  const recentBox = demoBox ?? populatedBoxes[0] ?? boxes[0];
  const preferPopulated =
    !demoBox && Boolean(boxes[0]) && boxes[0].id !== recentBox?.id;
  const errorCopy = boxesQuery.error ? getApiErrorCopy(boxesQuery.error) : null;
  const errorDetails =
    boxesQuery.error instanceof ApiCallError
      ? `请求 ID：${boxesQuery.error.meta.request_id}`
      : undefined;

  return (
    <div className="lab-home relative isolate">
      <PolygonField />
      <div className="lab-home-inner relative z-10">
      <FadeIn className="lab-page">
        <section className="relative overflow-hidden border-b border-border">
          <div className="hero-quiet pointer-events-none absolute inset-0" aria-hidden />
          <div className="relative overflow-hidden">
            <div className="relative mx-auto grid w-full max-w-6xl grid-cols-1 gap-10 px-4 pb-12 pt-16 sm:px-6 lg:min-h-[33rem] lg:grid-cols-[minmax(0,1.04fr)_minmax(0,0.96fr)] lg:items-center lg:gap-12 lg:pb-24 lg:pt-24">
              <div className="min-w-0">
                <p className="lab-kicker lab-rise" style={{ animationDelay: '40ms' }}>
                  研盒 · Research Workbench
                </p>
                <h1 className="mt-5 min-w-0 font-serif text-[length:var(--text-display)] font-light leading-[1.04] tracking-[-0.035em] text-ink [overflow-wrap:anywhere]">
                  <span className="lab-line-in block" style={{ animationDelay: '120ms' }}>
                    让每个结论，
                  </span>
                  <span className="lab-line-in block" style={{ animationDelay: '280ms' }}>
                    都能回到<span className="lab-spectrum-text">证据</span>。
                  </span>
                </h1>
                <p
                  className="lab-measure lab-rise mt-6 text-[15px] leading-7 text-ink-secondary"
                  style={{ animationDelay: '420ms' }}
                >
                  以课题为单位收拢文献、实验数据与分析结论。先把证据对齐，再决定能不能合并，让「结论从哪来」始终有据可查。
                </p>
                <div
                  className="lab-rise mt-8 flex flex-wrap items-center gap-3"
                  style={{ animationDelay: '540ms' }}
                >
                  {publicDemo ? null : (
                    <Button size="lg" onClick={() => setCreateOpen(true)}>
                      <Plus className="h-4 w-4" aria-hidden />
                      新建课题盒子
                    </Button>
                  )}
                  {recentBox ? (
                    <Button asChild variant="ghost" size="lg">
                      <Link to={`/box/${recentBox.id}`} className="group/demo">
                        {demoBox
                          ? '打开演示盒子'
                          : preferPopulated
                            ? '打开有资料的盒子'
                            : '继续最近的盒子'}
                        <ArrowRight
                          className="h-4 w-4 transition-transform duration-fast ease-out group-hover/demo:translate-x-1"
                          aria-hidden
                        />
                      </Link>
                    </Button>
                  ) : null}
                </div>
                <div
                  className="lab-rule-grow mt-10 max-w-md"
                  style={{ animationDelay: '640ms' }}
                >
                  <span className="lab-spectrum-line block h-px w-full" />
                  <p className="lab-mono mt-3 text-[10px] uppercase tracking-[0.14em] text-ink-muted">
                    Evidence first · conditions aligned · conclusions traceable
                  </p>
                </div>
              </div>

              <div className="relative hidden min-h-[20rem] lg:block" aria-hidden>
                <span className="lab-mono absolute bottom-0 right-0 text-[9px] uppercase tracking-[0.18em] text-ink-muted">
                  Fig. 01 — Evidence lattice
                </span>
              </div>
            </div>
          </div>

          <div className="border-t border-border">
            <ol className="mx-auto grid w-full max-w-6xl grid-cols-1 gap-x-10 gap-y-6 px-4 py-8 sm:grid-cols-2 sm:px-6 lg:grid-cols-4 lg:py-10">
              {WORKFLOW.map((step, index) => (
                <li
                  key={step.index}
                  className="group relative border-l-2 pl-4"
                  style={{ borderColor: `var(--spectrum-${index + 1})` }}
                >
                  <span className="lab-mono flex items-center gap-2 text-[10px] uppercase tracking-[0.16em] text-ink-muted">
                    <span
                      className="h-1.5 w-1.5 rotate-45 transition-transform duration-base ease-out group-hover:rotate-[135deg]"
                      style={{ background: `var(--spectrum-${index + 1})` }}
                      aria-hidden
                    />
                    {step.index}
                  </span>
                  <h2 className="mt-3 font-serif text-lg leading-tight text-ink transition-colors duration-fast ease-out group-hover:text-accent-ink">
                    {step.title}
                  </h2>
                  <p className="mt-1.5 text-xs leading-5 text-ink-secondary">
                    {step.description}
                  </p>
                </li>
              ))}
            </ol>
          </div>
        </section>
      </FadeIn>

      <div data-page-reveal className="lab-page">
        <div className="page-panel">
          <span className="panel-rail" aria-hidden />
          <span className="panel-index lab-mono" aria-hidden>
            02 / 06
          </span>
          <section id="projects" aria-labelledby="boxes-heading" className="mx-auto w-full max-w-6xl scroll-mt-20 px-4 py-14 sm:px-6">
          <div className="flex flex-wrap items-end justify-between gap-4 border-b border-border pb-4">
            <div>
              <p className="lab-kicker">Project index</p>
              <h2 id="boxes-heading" className="mt-2 font-serif text-3xl tracking-[-0.03em] text-ink">
                我的课题盒子
              </h2>
            </div>
            <span className="lab-mono pb-1 text-[10px] uppercase tracking-[0.12em] text-ink-muted">
              {boxesQuery.isPending || errorCopy ? '—' : `${boxes.length} 个`}
            </span>
          </div>

          {boxesQuery.isPending ? <BoxIndexSkeleton /> : null}

          {errorCopy ? (
            <ErrorState
              className="mt-6"
              variant="full"
              title={errorCopy.title}
              reason={errorCopy.reason}
              hint={errorCopy.hint}
              code={
                boxesQuery.error instanceof ApiCallError
                  ? boxesQuery.error.code
                  : undefined
              }
              details={errorDetails}
              onRetry={() => void boxesQuery.refetch()}
              retryable={
                boxesQuery.error instanceof ApiCallError
                  ? boxesQuery.error.retryable
                  : true
              }
              retrying={boxesQuery.isFetching}
            />
          ) : null}

          {!boxesQuery.isPending && !errorCopy && boxes.length === 0 ? (
            <EmptyState
              icon={FolderOpen}
              className="mt-6 bg-surface"
              title="还没有课题盒子"
              description="一个盒子收拢一个课题的论文、数据与分析。先建一个，再往里面放资料。"
              action={
                publicDemo ? undefined : (
                  <Button onClick={() => setCreateOpen(true)}>
                    <Plus className="h-4 w-4" aria-hidden />
                    新建课题盒子
                  </Button>
                )
              }
            />
          ) : null}

          {!boxesQuery.isPending && !errorCopy && boxes.length > 0 ? (
            <div
              className={
                boxes.length > 1
                  ? 'mt-4 grid grid-cols-1 gap-x-10 sm:grid-cols-2'
                  : 'mt-4'
              }
            >
              {boxes.map((box, index) => (
                <BoxCard
                  key={box.id}
                  box={box}
                  index={index + 1}
                  lastOpenedAt={lastOpenedByBox[box.id]}
                />
              ))}
            </div>
          ) : null}
        </section>
        </div>
      </div>

      <div data-page-reveal className="lab-page">
        <div className="page-panel">
          <span className="panel-rail" aria-hidden />
          <span className="panel-index lab-mono" aria-hidden>
            03 / 06
          </span>
          <StatementBand />
        </div>
      </div>
      <div data-page-reveal className="lab-page">
        <div className="page-panel">
          <span className="panel-rail" aria-hidden />
          <span className="panel-index lab-mono" aria-hidden>
            04 / 06
          </span>
          <MethodSection />
        </div>
      </div>
      <div data-page-reveal className="lab-page">
        <div className="page-panel">
          <span className="panel-rail" aria-hidden />
          <span className="panel-index lab-mono" aria-hidden>
            05 / 06
          </span>
          <CapabilitySection />
        </div>
      </div>
      <div data-page-reveal className="lab-page">
        <div className="page-panel">
          <span className="panel-rail" aria-hidden />
          <span className="panel-index lab-mono" aria-hidden>
            06 / 06
          </span>
          <ClosingCta
            showCreate={!publicDemo}
            onCreate={() => setCreateOpen(true)}
            demoHref={recentBox ? `/box/${recentBox.id}` : undefined}
            demoLabel={
              demoBox
                ? '打开演示盒子'
                : preferPopulated
                  ? '打开有资料的盒子'
                  : '继续最近的盒子'
            }
          />
          {demoMode || publicDemo ? null : (
            <footer className="mx-auto w-full max-w-6xl border-t border-border px-4 py-6 sm:px-6">
              <p className="lab-mono flex flex-wrap items-center gap-x-3 gap-y-1 text-[10px] uppercase tracking-[0.12em] text-ink-muted">
                <span>验收入口</span>
                <Link className="text-ink-secondary hover:text-accent-ink" to="/design-system">
                  设计系统
                </Link>
                <Link className="text-ink-secondary hover:text-accent-ink" to="/services-check">
                  服务自检
                </Link>
                <Link className="text-ink-secondary hover:text-accent-ink" to="/debug">
                  调试
                </Link>
              </p>
            </footer>
          )}
        </div>
      </div>

      <CreateBoxSheet open={createOpen} onOpenChange={setCreateOpen} />
      </div>
    </div>
  );
}
