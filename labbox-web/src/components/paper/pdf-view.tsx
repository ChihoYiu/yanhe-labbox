import { useCallback, useEffect, useRef, useState } from 'react';
import type { PDFDocumentProxy, RenderTask } from 'pdfjs-dist';
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import { Loader2 } from 'lucide-react';
import { ErrorState } from '@/components/ui/error-state';
import { Skeleton } from '@/components/ui/skeleton';
import { errorMessage } from '@/lib/errors';
import type { ReaderJump } from './text-column';

interface PdfViewProps {
  url: string;
  jumpTo: ReaderJump | null;
  onNumPages: (count: number) => void;
  onPageChange: (page: number) => void;
}

const A4_RATIO = 612 / 792;

export function PdfView({ url, jumpTo, onNumPages, onPageChange }: PdfViewProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null);
  const [numPages, setNumPages] = useState(0);
  const [currentPage, setCurrentPage] = useState(1);
  const [error, setError] = useState<unknown>(null);
  const [retryKey, setRetryKey] = useState(0);
  const callbacks = useRef({ onNumPages, onPageChange });
  callbacks.current = { onNumPages, onPageChange };

  useEffect(() => {
    let cancelled = false;
    let loaded: PDFDocumentProxy | null = null;
    setDoc(null);
    setNumPages(0);
    setError(null);

    void (async () => {
      try {
        // pdfjs 只在真正进入 PDF 视图时加载。
        const pdfjs = await import('pdfjs-dist');
        pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;
        loaded = await pdfjs.getDocument({ url }).promise;
        if (cancelled) {
          void loaded.destroy();
          return;
        }
        setDoc(loaded);
        setNumPages(loaded.numPages);
        callbacks.current.onNumPages(loaded.numPages);
        setCurrentPage(1);
        callbacks.current.onPageChange(1);
      } catch (cause) {
        if (!cancelled) setError(cause);
      }
    })();

    return () => {
      cancelled = true;
      if (loaded) void loaded.destroy();
    };
  }, [url, retryKey]);

  useEffect(() => {
    if (!numPages) return;
    const container = containerRef.current;
    if (!container) return;
    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((entry) => entry.isIntersecting)
          .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
        if (!visible) return;
        const page = Number((visible.target as HTMLElement).dataset.pdfPage);
        if (page && page !== currentPage) {
          setCurrentPage(page);
          callbacks.current.onPageChange(page);
        }
      },
      { root: container, rootMargin: '-45% 0px -45% 0px', threshold: 0 },
    );
    container
      .querySelectorAll<HTMLElement>('[data-pdf-page]')
      .forEach((element) => observer.observe(element));
    return () => observer.disconnect();
  }, [numPages, currentPage]);

  const jump = useCallback((page: number) => {
    const target = containerRef.current?.querySelector<HTMLElement>(
      `[data-pdf-page="${page}"]`,
    );
    if (!target) return;
    setCurrentPage(page);
    callbacks.current.onPageChange(page);
    target.scrollIntoView({
      behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches
        ? 'auto'
        : 'smooth',
      block: 'start',
    });
  }, []);

  useEffect(() => {
    if (doc && jumpTo) jump(jumpTo.page);
  }, [doc, jumpTo, jump]);

  if (error) {
    return (
      <ErrorState
        className="mx-auto max-w-2xl"
        variant="card"
        title="PDF 原件加载失败"
        reason={errorMessage(error)}
        hint="重新加载；如果仍然失败，可以切换回文本视图阅读已解析正文。"
        onRetry={() => setRetryKey((value) => value + 1)}
        retryLabel="重新加载"
      />
    );
  }

  if (!doc || !numPages) {
    return (
      <div className="mx-auto max-w-3xl space-y-4" role="status" aria-label="正在加载 PDF">
        <div className="flex items-center gap-2 text-xs text-ink-muted">
          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
          正在加载 PDF 原件…
        </div>
        <Skeleton className="mx-auto aspect-[612/792] w-full max-w-2xl" />
      </div>
    );
  }

  const renderFrom = Math.max(1, currentPage - 1);
  const renderTo = Math.min(numPages, currentPage + 1);

  return (
    <div
      ref={containerRef}
      className="mx-auto max-h-[74vh] w-full overflow-y-auto"
      aria-label="PDF 正文"
    >
      <div className="mx-auto flex max-w-3xl flex-col items-center gap-4 pb-8">
        {Array.from({ length: numPages }, (_, index) => index + 1).map((page) => (
          <div
            key={page}
            data-pdf-page={page}
            style={page >= renderFrom && page <= renderTo ? undefined : { aspectRatio: A4_RATIO }}
            className="relative w-full overflow-hidden rounded-sm border border-border bg-surface shadow-sm"
          >
            {page >= renderFrom && page <= renderTo ? (
              <PdfCanvas key={`${page}-${retryKey}`} doc={doc} page_number={page} />
            ) : (
              <button
                type="button"
                onClick={() => jump(page)}
                className="flex h-full min-h-[540px] w-full flex-col items-center justify-center gap-2 text-xs text-ink-muted transition-colors duration-fast ease-standard hover:bg-bg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent-ring"
              >
                <span className="nums">第 {page} 页</span>
                <span>滚动到附近后自动渲染</span>
              </button>
            )}
            <span className="pointer-events-none absolute bottom-2 right-3 text-[10px] text-ink-muted nums">
              {page} / {numPages}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

function PdfCanvas({ doc, page_number }: { doc: PDFDocumentProxy; page_number: number }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [rendered, setRendered] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let task: RenderTask | undefined;
    setRendered(false);
    setFailed(null);

    void (async () => {
      try {
        const page = await doc.getPage(page_number);
        if (cancelled) return;
        const canvas = canvasRef.current;
        const context = canvas?.getContext('2d');
        if (!canvas || !context) return;

        const base = page.getViewport({ scale: 1 });
        const cssWidth = canvas.parentElement?.clientWidth ?? base.width;
        const scale = Math.min(Math.max(cssWidth / base.width, 0.5), 2);
        const ratio = Math.min(window.devicePixelRatio || 1, 2);
        const viewport = page.getViewport({ scale: scale * ratio });

        canvas.width = Math.floor(viewport.width);
        canvas.height = Math.floor(viewport.height);
        canvas.style.width = '100%';
        canvas.style.height = 'auto';

        task = page.render({ canvas, canvasContext: context, viewport });
        await task.promise;
        if (!cancelled) setRendered(true);
      } catch (cause) {
        if (cancelled) return;
        if (cause instanceof Error && cause.name === 'RenderingCancelledException') return;
        setFailed(errorMessage(cause, '无法渲染这一页。'));
      }
    })();

    return () => {
      cancelled = true;
      task?.cancel();
    };
  }, [doc, page_number]);

  return (
    <div className="relative">
      {!rendered && !failed ? (
        <div
          role="status"
          aria-label={`正在渲染第 ${page_number} 页`}
          style={{ aspectRatio: A4_RATIO }}
          className="flex w-full items-center justify-center bg-bg"
        >
          <Loader2 className="h-4 w-4 animate-spin text-ink-muted" aria-hidden />
        </div>
      ) : null}
      {failed ? (
        <div
          style={{ aspectRatio: A4_RATIO }}
          className="flex w-full flex-col items-center justify-center gap-1 px-4 text-center text-xs text-ink-muted"
        >
          <span className="text-error">第 {page_number} 页渲染失败</span>
          <span>{failed}</span>
        </div>
      ) : null}
      <canvas
        ref={canvasRef}
        aria-label={`PDF 第 ${page_number} 页`}
        className={`block w-full transition-opacity duration-base ease-standard ${
          rendered ? 'opacity-100' : 'opacity-0'
        }`}
      />
    </div>
  );
}
