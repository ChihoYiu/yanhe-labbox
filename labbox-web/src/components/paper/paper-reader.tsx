import { useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { FileWarning, RefreshCw, Sparkles } from 'lucide-react';
import type {
  ExperimentInfo,
  StructuredValue,
  TranslationSegment,
} from '@/contracts/domain';
import { services } from '@/services';
import { getAuthHeaders } from '@/lib/api';
import { ApiCallError, errorMessage, unwrap } from '@/lib/errors';
import { getApiErrorCopy } from '@/lib/api-error-copy';
import { getErrorMessage } from '@/lib/copy/error-codes';
import { useWorkspace } from '@/stores/workspace';
import { useEvidenceLanding } from '@/hooks/use-evidence-landing';
import { EvidenceFallbackPanel } from '@/components/common/evidence-fallback-panel';
import { EvidenceLink } from '@/components/common/evidence-link';
import { useIsWide } from '@/hooks/use-media-query';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { ErrorState } from '@/components/ui/error-state';
import { Skeleton } from '@/components/ui/skeleton';
import { toast } from '@/components/ui/toast';
import { cn } from '@/lib/utils';
import { WorkspacePage } from '@/pages/box/page-shell';
import {
  FONT_SIZES,
  buildReaderPages,
  buildTranslationMap,
  flattenReaderPages,
  type ReaderParagraph,
  type ReaderView,
} from './reader-model';
import { ReaderToolbar } from './reader-toolbar';
import { OriginalColumn, TranslationColumn, type ReaderJump } from './text-column';
import { ParallelView } from './parallel-view';
import { PdfView } from './pdf-view';
import {
  SelectionToolbar,
  type SelectionToolbarState,
} from './selection-toolbar';

type ToolbarState = SelectionToolbarState & {
  paragraph: ReaderParagraph;
  excerpt: string;
};

function selectedTextWithin(element: HTMLElement): string {
  const selection = window.getSelection();
  if (!selection || selection.isCollapsed) return '';
  const text = selection.toString().trim();
  if (!text) return '';
  try {
    if (!element.contains(selection.getRangeAt(0).commonAncestorContainer)) return '';
  } catch {
    return '';
  }
  return text;
}

function ReaderSkeleton({ withTitle = false }: { withTitle?: boolean }) {
  return (
    <WorkspacePage className="max-w-6xl">
      {withTitle ? (
        <div className="space-y-3">
          <Skeleton className="h-3 w-16" />
          <Skeleton className="h-8 w-3/4" />
          <Skeleton className="h-3 w-1/3" />
        </div>
      ) : null}
      <div className="mx-auto mt-8 w-full max-w-[68ch] space-y-6" role="status" aria-label="正文加载中">
        {[0, 1, 2, 3].map((group) => (
          <Skeleton key={group} variant="paragraph" />
        ))}
      </div>
    </WorkspacePage>
  );
}

export function PaperReader({ paper_id }: { paper_id: string }) {
  const queryClient = useQueryClient();
  const isWide = useIsWide();
  const agentOpen = useWorkspace((state) => state.agentOpen);
  const setAgentOpen = useWorkspace((state) => state.setAgentOpen);
  const setAgentDrawerOpen = useWorkspace((state) => state.setAgentDrawerOpen);
  const setAgentContext = useWorkspace((state) => state.setAgentContext);

  const [reparsing, setReparsing] = useState(false);
  const [translatingAll, setTranslatingAll] = useState(false);
  const [view, setView] = useState<ReaderView>('original');
  const [fontSizeIndex, setFontSizeIndex] = useState(1);
  const [toolbar, setToolbar] = useState<ToolbarState | null>(null);
  const [activePid, setActivePid] = useState<string | null>(null);
  const [pendingPids, setPendingPids] = useState<Set<string>>(new Set());
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [freshPids, setFreshPids] = useState<Set<string>>(new Set());
  const [expandedPids, setExpandedPids] = useState<Set<string>>(new Set());
  const [jumpTo, setJumpTo] = useState<ReaderJump | null>(null);
  const [currentPage, setCurrentPage] = useState(1);
  const [pdfPageCount, setPdfPageCount] = useState(0);
  const [pdfBlobUrl, setPdfBlobUrl] = useState<string | null>(null);
  const [pdfBlobError, setPdfBlobError] = useState<string | null>(null);

  const query = useQuery({
    queryKey: ['paper', paper_id],
    queryFn: ({ signal }) => services.papers.getPaper(paper_id, { signal }).then(unwrap),
    enabled: Boolean(paper_id),
    staleTime: 60_000,
    refetchInterval: (current) => {
      const status = current.state.data?.processing_status;
      return status === 'queued' || status === 'processing' ? 1800 : false;
    },
  });

  const paper = query.data;
  const landing = useEvidenceLanding(Boolean(paper));
  const readerReady = Boolean(
    paper &&
      (paper.processing_status === 'completed' ||
        paper.processing_status === 'partial') &&
      paper.pages.length > 0,
  );

  const translationsQuery = useQuery({
    queryKey: ['translations', paper_id],
    queryFn: ({ signal }) =>
      services.papers.listTranslations(paper_id, undefined, { signal }).then(unwrap),
    enabled: readerReady,
    staleTime: 60_000,
  });

  const pdfSourceQuery = useQuery({
    queryKey: ['pdf-source', paper_id],
    queryFn: ({ signal }) => services.papers.getPdfSource(paper_id, { signal }).then(unwrap),
    enabled: readerReady,
    staleTime: 5 * 60_000,
    retry: 1,
  });

  const experimentQuery = useQuery({
    queryKey: ['experiments', paper_id],
    queryFn: ({ signal }) =>
      services.papers
        .listExperimentInfos(paper?.box_id ?? '', paper_id, { signal })
        .then(unwrap),
    enabled: readerReady && Boolean(paper?.box_id),
    staleTime: 5 * 60_000,
    retry: false,
  });

  const pages = useMemo(
    () => buildReaderPages(paper?.pages ?? []),
    [paper?.pages],
  );
  const allParagraphs = useMemo(() => flattenReaderPages(pages), [pages]);
  const translationMap = useMemo(
    () => buildTranslationMap(translationsQuery.data),
    [translationsQuery.data],
  );

  const pdfUrl = pdfSourceQuery.data?.url ?? null;
  const authMode = import.meta.env.VITE_AUTH_MODE;

  useEffect(() => {
    if (!pdfUrl || authMode !== 'bearer') {
      setPdfBlobUrl(null);
      setPdfBlobError(null);
      return;
    }
    let revoked: string | null = null;
    const controller = new AbortController();
    setPdfBlobUrl(null);
    setPdfBlobError(null);
    void fetch(pdfUrl, {
      headers: getAuthHeaders(),
      signal: controller.signal,
    })
      .then((response) => {
        if (!response.ok) throw new Error(`PDF 请求失败（HTTP ${response.status}）`);
        return response.blob();
      })
      .then((blob) => {
        revoked = URL.createObjectURL(blob);
        setPdfBlobUrl(revoked);
      })
      .catch((cause) => {
        if (!controller.signal.aborted) {
          setPdfBlobError(errorMessage(cause, 'PDF 原件加载失败。'));
        }
      });
    return () => {
      controller.abort();
      if (revoked) URL.revokeObjectURL(revoked);
    };
  }, [pdfUrl, authMode]);

  const playablePdfUrl =
    authMode === 'bearer' ? pdfBlobUrl : pdfUrl;
  const availableViews = useMemo<ReaderView[]>(() => {
    const base: ReaderView[] = ['original', 'translation', 'parallel'];
    return playablePdfUrl ? [...base, 'pdf'] : base;
  }, [playablePdfUrl]);

  useEffect(() => {
    if (view === 'pdf' && !playablePdfUrl) setView('original');
  }, [view, playablePdfUrl]);

  useEffect(() => {
    setToolbar(null);
    setActivePid(null);
  }, [view, paper_id]);

  const fontSize = FONT_SIZES[fontSizeIndex]?.size ?? 16;

  if (query.isPending) return <ReaderSkeleton withTitle />;

  if (query.error) {
    const copy = getApiErrorCopy(query.error);
    return (
      <WorkspacePage>
        <ErrorState
          title={copy.title}
          reason={copy.reason}
          hint={copy.hint}
          details={
            query.error instanceof ApiCallError
              ? `request_id: ${query.error.meta.request_id}`
              : undefined
          }
          onRetry={() => void query.refetch()}
          retrying={query.isFetching}
        />
      </WorkspacePage>
    );
  }

  if (!paper) return null;

  const hasSource = Boolean(
    (paper.source_url && /^https?:\/\//.test(paper.source_url)) || paper.doi,
  );
  const sourceHref = paper.source_url ?? (paper.doi ? `https://doi.org/${paper.doi}` : null);
  const usablePages = paper.pages.length > 0;
  const pageNumbers =
    view === 'pdf'
      ? Array.from(
          { length: pdfPageCount || pdfSourceQuery.data?.page_count || 0 },
          (_, index) => index + 1,
        )
      : paper.pages.map((page) => page.page_number);

  function openAgent(excerpt: string | null, paragraph: ReaderParagraph | null) {
    setAgentContext({
      box_id: paper!.box_id,
      paper_id: paper!.id,
      paper_title: paper!.title ?? '未命名论文',
      page_number: paragraph?.page_number ?? currentPage,
      paragraph_index: paragraph?.paragraph_index ?? null,
      excerpt,
    });
    setAgentOpen(true);
    if (!isWide) setAgentDrawerOpen(true);
  }

  function handleSelect(paragraph: ReaderParagraph, element: HTMLElement) {
    const selected = selectedTextWithin(element);
    let top = 0;
    let left = 0;
    let below = true;
    if (selected) {
      const selection = window.getSelection();
      if (selection && selection.rangeCount > 0) {
        const rect = selection.getRangeAt(0).getBoundingClientRect();
        below = rect.bottom + 56 < window.innerHeight;
        top = below ? rect.bottom + 8 : rect.top - 48;
        left = rect.left + rect.width / 2 - 134;
      }
    } else {
      const rect = element.getBoundingClientRect();
      below = rect.bottom + 56 < window.innerHeight;
      top = below ? rect.bottom + 8 : rect.top - 48;
      left = rect.left + Math.min(rect.width / 2, 180);
    }
    setActivePid(paragraph.pid);
    setToolbar({
      pid: paragraph.pid,
      paragraph,
      excerpt: selected || paragraph.text,
      top: Math.max(8, Math.min(top, window.innerHeight - 56)),
      left,
    });
  }

  async function translateParagraph(paragraph: ReaderParagraph) {
    if (!paper || pendingPids.has(paragraph.pid)) return;
    const pid = paragraph.pid;
    setPendingPids((prev) => new Set(prev).add(pid));
    setErrors((prev) => {
      const next = { ...prev };
      delete next[pid];
      return next;
    });
    setExpandedPids((prev) => new Set(prev).add(pid));
    try {
      const response = await services.papers.translateSegment(
        paper.id,
        paragraph.page_number,
        paragraph.paragraph_index,
      );
      if (!response.ok) throw new ApiCallError(response.error, response.meta);
      const segment = response.data;
      if (response.warnings && response.warnings.length > 0) {
        toast('info', '译文提示', response.warnings.join('；'));
      }
      queryClient.setQueryData<TranslationSegment[]>(['translations', paper_id], (previous) => {
        const list = (previous ?? []).filter(
          (item) =>
            !(
              item.page_number === segment.page_number &&
              item.paragraph_index === segment.paragraph_index
            ),
        );
        return [...list, segment].sort(
          (a, b) => a.page_number - b.page_number || a.paragraph_index - b.paragraph_index,
        );
      });
      setFreshPids((prev) => new Set(prev).add(pid));
    } catch (cause) {
      setErrors((prev) => ({ ...prev, [pid]: errorMessage(cause, '这一段翻译失败，请重试。') }));
    } finally {
      setPendingPids((prev) => {
        const next = new Set(prev);
        next.delete(pid);
        return next;
      });
    }
  }

  function closeToolbar() {
    setToolbar(null);
    setActivePid(null);
  }

  function handleToolbarTranslate() {
    if (!toolbar) return;
    const paragraph = toolbar.paragraph;
    closeToolbar();
    void translateParagraph(paragraph);
  }

  function handleToolbarAsk() {
    if (!toolbar) return;
    openAgent(toolbar.excerpt, toolbar.paragraph);
    closeToolbar();
  }

  function handleToolbarQuote() {
    if (!toolbar) return;
    openAgent(toolbar.excerpt, toolbar.paragraph);
    toast('success', '已引用这一段', '引用内容已带入 Agent 上下文，可在 P9 中直接提问。');
    closeToolbar();
  }

  function jump(page: number) {
    setCurrentPage(page);
    setJumpTo({ page, nonce: Date.now() });
  }

  function changeView(next: ReaderView) {
    if (next === view) return;
    setView(next);
    if (pageNumbers.includes(currentPage)) {
      setJumpTo({ page: currentPage, nonce: Date.now() });
    }
  }

  async function handleReparse() {
    if (!paper) return;
    setReparsing(true);
    try {
      const updated = await services.papers.reparsePaper(paper.id).then(unwrap);
      queryClient.setQueryData(['paper', paper.id], updated);
      void queryClient.invalidateQueries({ queryKey: ['papers', paper.box_id] });
      toast('success', '已重新开始解析', '解析完成后正文会自动刷新。');
    } catch (cause) {
      toast('error', '重新解析失败', errorMessage(cause));
    } finally {
      setReparsing(false);
    }
  }

  async function handleTranslateAll() {
    if (!paper || translatingAll) return;
    setTranslatingAll(true);
    try {
      const response = await services.papers.translatePaper(paper.id);
      if (!response.ok) {
        throw new ApiCallError(response.error, response.meta);
      }
      queryClient.setQueryData<TranslationSegment[]>(
        ['translations', paper_id],
        response.data,
      );
      if (response.warnings && response.warnings.length > 0) {
        toast('info', '翻译结果提示', response.warnings.join('；'));
      } else {
        toast('success', '翻译已更新', '已切换到译文视图。');
      }
      setView('translation');
    } catch (cause) {
      toast('error', '翻译未完成', errorMessage(cause));
    } finally {
      setTranslatingAll(false);
    }
  }

  const translating =
    paper.processing_status === 'queued' || paper.processing_status === 'processing';
  const isFailed = paper.processing_status === 'failed';
  const isPartial = paper.processing_status === 'partial';
  const failedReason = getErrorMessage(
    paper.error?.code,
    paper.error?.message ?? '解析器没有返回细节。',
  );
  const partialReason =
    paper.warnings.length > 0
      ? paper.warnings.join('；')
      : '解析器没有说明缺失范围，引用前请核对原文。';
  const showTranslationsError =
    (view === 'translation' || view === 'parallel') && translationsQuery.error
      ? getApiErrorCopy(translationsQuery.error)
      : null;
  const toolbarSegment = toolbar ? translationMap.get(toolbar.pid) : undefined;
  const canTranslate =
    Boolean(toolbar) &&
    (view !== 'translation' || !toolbarSegment);

  return (
    <WorkspacePage className="max-w-6xl">
      <div data-paper-top />
      <ReaderToolbar
        paper={paper}
        view={view}
        availableViews={availableViews}
        fontSizeIndex={fontSizeIndex}
        pageNumbers={pageNumbers}
        currentPage={currentPage}
        reparsing={reparsing}
        translatingAll={translatingAll}
        onViewChange={changeView}
        onFontSizeChange={setFontSizeIndex}
        onJump={jump}
        onReparse={() => void handleReparse()}
        onTranslateAll={() => void handleTranslateAll()}
      />

      {isFailed ? (
        <ErrorState
          className="mt-4"
          variant="card"
          code={paper.error?.code}
          reason={failedReason}
          onRetry={() => void handleReparse()}
          retrying={reparsing}
          retryLabel="重新解析"
        />
      ) : isPartial ? (
        <div
          role="status"
          className="mt-4 flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-warn bg-surface px-3 py-2 text-xs leading-relaxed text-ink-secondary"
        >
          <span className="lab-mono text-[9px] font-medium uppercase tracking-[0.12em] text-warn">正文不完整</span>
          <span aria-hidden>/</span>
          <span>{partialReason}</span>
          <button
            type="button"
            onClick={() => void handleReparse()}
            disabled={reparsing}
            className="ml-auto inline-flex items-center gap-1 rounded-sm text-xs text-ink-secondary underline-offset-2 transition-colors duration-fast ease-standard hover:text-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring disabled:opacity-50"
          >
            <RefreshCw className={cn('h-3 w-3', reparsing && 'animate-spin')} aria-hidden />
            重新解析
          </button>
        </div>
      ) : null}

      {translating ? (
        <div
          role="status"
          className="mt-4 flex items-center gap-2 border border-border bg-surface px-3.5 py-2.5 text-xs text-ink-secondary"
        >
          <span className="inline-block h-1.5 w-1.5 animate-pulse rounded-full bg-accent" aria-hidden />
          正在解析正文，完成后会自动刷新，期间可以先浏览其他资料。
        </div>
      ) : null}

      {pdfBlobError ? (
        <div
          role="status"
          className="mt-4 border-t border-warn bg-surface px-3 py-2 text-xs leading-relaxed text-ink-secondary"
        >
          <span className="lab-mono mr-2 text-[9px] uppercase tracking-[0.1em] text-warn">
            PDF
          </span>
          {pdfBlobError} 仍可继续使用原文、译文与并排视图。
        </div>
      ) : null}

      <section className="mt-8">
        <p className="lab-kicker">摘要 · Abstract</p>
        <p className="lab-measure mt-2 text-sm leading-7 text-ink-secondary">
          {paper.abstract || '这篇论文还没有摘要。'}
        </p>
      </section>

      <ExperimentInfoSection experiments={experimentQuery.data} />

      <section className="mt-10">
        <div className="mb-4 flex items-baseline justify-between gap-3 border-b border-border pb-2">
          <div>
            <p className="lab-kicker">正文 · Full text</p>
            <h2 className="mt-1 font-serif text-2xl tracking-[-0.02em] text-ink">阅读</h2>
          </div>
          <span className="lab-mono text-[10px] uppercase tracking-[0.1em] text-ink-muted">
            {paper.pages.length} pages / {allParagraphs.length} paragraphs
          </span>
        </div>

        {translating ? (
          <div className="mx-auto w-full max-w-[68ch] space-y-6" aria-hidden>
            {[0, 1, 2].map((group) => (
              <Skeleton key={group} variant="paragraph" />
            ))}
          </div>
        ) : !usablePages ? (
          isFailed ? null : (
            <EmptyState
              className="mt-3"
              icon={FileWarning}
              title="正文为空"
              description="解析成功但没有提取到段落。可以重新导入一份带有文本层的 PDF，或粘贴正文重建。"
              action={
                <Button variant="secondary" loading={reparsing} onClick={() => void handleReparse()}>
                  {!reparsing ? <RefreshCw className="h-3.5 w-3.5" aria-hidden /> : null}
                  重新解析
                </Button>
              }
            />
          )
        ) : view === 'pdf' && playablePdfUrl ? (
          <PdfView
            url={playablePdfUrl}
            jumpTo={jumpTo}
            onNumPages={setPdfPageCount}
            onPageChange={setCurrentPage}
          />
        ) : showTranslationsError ? (
          <ErrorState
            className="mx-auto max-w-2xl"
            variant="card"
            title={showTranslationsError.title}
            reason={showTranslationsError.reason}
            hint={showTranslationsError.hint}
            code={
              translationsQuery.error instanceof ApiCallError
                ? translationsQuery.error.code
                : undefined
            }
            details={
              translationsQuery.error instanceof ApiCallError
                ? `request_id: ${translationsQuery.error.meta.request_id}`
                : undefined
            }
            onRetry={() => void translationsQuery.refetch()}
            retryable={
              translationsQuery.error instanceof ApiCallError
                ? translationsQuery.error.retryable
                : true
            }
            retrying={translationsQuery.isFetching}
          />
        ) : view === 'original' ? (
          <OriginalColumn
            pages={pages}
            fontSize={fontSize}
            translations={translationMap}
            pendingPids={pendingPids}
            errors={errors}
            freshPids={freshPids}
            expandedPids={expandedPids}
            activePid={activePid}
            jumpTo={jumpTo}
            onSelect={handleSelect}
            onTranslate={(paragraph) => void translateParagraph(paragraph)}
          />
        ) : view === 'translation' ? (
          <TranslationColumn
            pages={pages}
            fontSize={fontSize}
            translations={translationMap}
            pendingPids={pendingPids}
            errors={errors}
            freshPids={freshPids}
            expandedPids={expandedPids}
            activePid={activePid}
            jumpTo={jumpTo}
            onSelect={handleSelect}
            onTranslate={(paragraph) => void translateParagraph(paragraph)}
          />
        ) : (
          <ParallelView
            pages={pages}
            fontSize={fontSize}
            translations={translationMap}
            pendingPids={pendingPids}
            errors={errors}
            activePid={activePid}
            jumpTo={jumpTo}
            onSelect={handleSelect}
            onTranslate={(paragraph) => void translateParagraph(paragraph)}
          />
        )}
      </section>

      {hasSource && sourceHref ? (
        <div className="mt-6">
          <a
            href={sourceHref}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-sm text-xs text-ink-secondary transition-colors duration-fast ease-standard hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
          >
            打开原文来源
          </a>
        </div>
      ) : null}

      <button
        type="button"
        onClick={() => openAgent(toolbar?.excerpt ?? null, toolbar?.paragraph ?? null)}
        aria-label="向 Agent 提问（带入当前论文上下文）"
        className={cn(
          'fixed bottom-6 z-30 inline-flex h-10 items-center gap-2 rounded-sm border border-border bg-surface px-4 text-[11px] font-medium text-ink-secondary shadow-md max-sm:hidden',
          'transition-[color,border-color,box-shadow,transform] duration-fast ease-out hover:-translate-y-0.5 hover:border-ink-muted hover:text-ink hover:shadow-lg',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring focus-visible:ring-offset-2 focus-visible:ring-offset-bg',
          'right-5',
          agentOpen ? 'xl:right-[404px]' : 'xl:right-[80px]',
        )}
      >
        <Sparkles className="h-3.5 w-3.5" aria-hidden />
        向 Agent 提问
      </button>

      {landing.panel ? (
        <EvidenceFallbackPanel
          quote={landing.panel.quote}
          hint={landing.panel.hint}
          onClose={landing.dismiss}
        />
      ) : null}

      <SelectionToolbar
        state={toolbar}
        canTranslate={canTranslate}
        onTranslate={handleToolbarTranslate}
        onAsk={handleToolbarAsk}
        onQuote={handleToolbarQuote}
        onClose={closeToolbar}
      />
    </WorkspacePage>
  );
}

const EXPERIMENT_CATEGORIES: Array<{
  key: 'conditions' | 'variables' | 'results' | 'methods' | 'materials';
  label: string;
}> = [
  { key: 'conditions', label: '实验条件' },
  { key: 'variables', label: '变量' },
  { key: 'results', label: '结果' },
  { key: 'methods', label: '方法' },
  { key: 'materials', label: '材料' },
];

function valueText(entry: StructuredValue): string {
  const value =
    entry.raw_value ??
    (entry.normalized_value === null || entry.normalized_value === undefined
      ? null
      : String(entry.normalized_value));
  if (!value) return '未报告';
  return entry.unit && !value.includes(entry.unit) ? `${value} ${entry.unit}` : value;
}

function ExperimentInfoSection({ experiments }: { experiments?: ExperimentInfo[] }) {
  if (!experiments || experiments.length === 0) return null;
  return (
    <>
      {experiments.map((experiment) => (
        <ExperimentSection key={experiment.id} experiment={experiment} />
      ))}
    </>
  );
}

function ExperimentSection({ experiment }: { experiment: ExperimentInfo }) {
  const groups = EXPERIMENT_CATEGORIES.map((category) => ({
    ...category,
    entries: (experiment[category.key] ?? []) as StructuredValue[],
  })).filter((group) => group.entries.length > 0);
  if (groups.length === 0 && !experiment.research_object && !experiment.name) return null;

  return (
    <section className="mt-8 border-y border-border py-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <p className="lab-kicker">实验信息 · Experiment</p>
          <h2 className="mt-1 font-serif text-xl tracking-[-0.02em] text-ink">
            {experiment.name || experiment.research_object || '规则抽取结果'}
          </h2>
        </div>
        <span className="lab-mono text-[9px] uppercase tracking-[0.1em] text-ink-muted">
          规则抽取 · 需核对
        </span>
      </div>

      {experiment.research_object ? (
        <p className="mt-2 text-xs leading-6 text-ink-secondary">
          研究对象：{experiment.research_object}
        </p>
      ) : null}

      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        {groups.map((group) => (
          <div key={group.key} className="border border-border bg-surface px-3 py-2.5">
            <p className="lab-mono text-[9px] uppercase tracking-[0.12em] text-ink-muted">
              {group.label}
            </p>
            <ul className="mt-1.5 space-y-1.5">
              {group.entries.slice(0, 8).map((entry, index) => (
                <li
                  key={`${group.key}-${entry.name}-${index}`}
                  className="flex flex-wrap items-baseline gap-x-2 text-xs leading-5 text-ink-secondary"
                >
                  <span className="text-ink-muted">{entry.name}</span>
                  <span>{valueText(entry)}</span>
                  {entry.evidence_ids.length > 0 ? (
                    <span className="flex items-center gap-1">
                      {entry.evidence_ids.slice(0, 2).map((evidence_id) => (
                        <EvidenceLink
                          key={evidence_id}
                          evidence_id={evidence_id}
                          variant="badge"
                          label="·"
                        />
                      ))}
                    </span>
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>

      {experiment.limitations.length > 0 ? (
        <p className="mt-3 text-[11px] leading-5 text-ink-muted">
          论文自述局限：{experiment.limitations.join('；')}
        </p>
      ) : null}
    </section>
  );
}
