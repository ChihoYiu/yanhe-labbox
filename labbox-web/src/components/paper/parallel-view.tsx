import { useEffect, useRef, useState, type MouseEvent } from 'react';
import type { TranslationSegment } from '@/contracts/domain';
import { ErrorState } from '@/components/ui/error-state';
import { Skeleton } from '@/components/ui/skeleton';
import { cn } from '@/lib/utils';
import { READER_LINE_HEIGHT, type ReaderPage, type ReaderParagraph } from './reader-model';
import type { ReaderJump } from './text-column';
import { InlineTranslateAction } from './translation-block';

interface ParallelViewProps {
  pages: ReaderPage[];
  fontSize: number;
  translations: Map<string, TranslationSegment>;
  pendingPids: ReadonlySet<string>;
  errors: Record<string, string>;
  activePid: string | null;
  jumpTo: ReaderJump | null;
  onSelect: (paragraph: ReaderParagraph, element: HTMLElement) => void;
  onTranslate: (paragraph: ReaderParagraph) => void;
}

function selectionTextWithin(element: HTMLElement): string {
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

export function ParallelView({
  pages,
  fontSize,
  translations,
  pendingPids,
  errors,
  activePid,
  jumpTo,
  onSelect,
  onTranslate,
}: ParallelViewProps) {
  const leftRef = useRef<HTMLDivElement>(null);
  const rightRef = useRef<HTMLDivElement>(null);
  const syncing = useRef<'left' | 'right' | null>(null);
  const lastSelectionRef = useRef(0);
  const [hoverPid, setHoverPid] = useState<string | null>(null);
  const highlightPid = hoverPid ?? activePid;

  useEffect(() => {
    if (!jumpTo) return;
    const behavior: ScrollBehavior = window.matchMedia('(prefers-reduced-motion: reduce)')
      .matches
      ? 'auto'
      : 'smooth';
    for (const container of [leftRef.current, rightRef.current]) {
      const target = container?.querySelector<HTMLElement>(`[data-page="${jumpTo.page}"]`);
      target?.scrollIntoView({ behavior, block: 'start' });
    }
  }, [jumpTo]);

  function syncScroll(source: 'left' | 'right') {
    if (syncing.current && syncing.current !== source) return;
    const from = source === 'left' ? leftRef.current : rightRef.current;
    const to = source === 'left' ? rightRef.current : leftRef.current;
    if (!from || !to) return;
    if (window.matchMedia('(max-width: 1023px)').matches) return;
    syncing.current = source;
    const fromRange = from.scrollHeight - from.clientHeight;
    const toRange = to.scrollHeight - to.clientHeight;
    const ratio = fromRange > 0 ? from.scrollTop / fromRange : 0;
    to.scrollTop = Math.max(0, ratio * toRange);
    window.requestAnimationFrame(() => {
      syncing.current = null;
    });
  }

  function handleMouseUp(event: MouseEvent<HTMLElement>, paragraph: ReaderParagraph) {
    if (selectionTextWithin(event.currentTarget)) {
      lastSelectionRef.current = Date.now();
      onSelect(paragraph, event.currentTarget);
    }
  }

  function handleClick(event: MouseEvent<HTMLElement>, paragraph: ReaderParagraph) {
    if (Date.now() - lastSelectionRef.current < 300) return;
    if ((event.target as HTMLElement).closest('button, a, select, input')) return;
    onSelect(paragraph, event.currentTarget);
  }

  return (
    <div className="grid gap-6 lg:grid-cols-2 lg:gap-0">
      <div className="lg:pr-6">
        <p className="mb-2 text-[11px] font-medium uppercase tracking-[0.12em] text-ink-muted">
          原文
        </p>
        <div
          ref={leftRef}
          data-reader-column="original"
          onScroll={() => syncScroll('left')}
          className="min-h-0 lg:max-h-[72vh] lg:overflow-y-auto lg:pr-1"
        >
          {pages.map((page) => (
            <section key={page.page_number} data-page={page.page_number} className="relative mb-8">
              <PageMarker page_number={page.page_number} />
              <div className="space-y-4">
                {page.paragraphs.map((paragraph) => (
                  <div
                    key={paragraph.pid}
                    data-paragraph-id={paragraph.pid}
                    data-active={highlightPid === paragraph.pid || undefined}
                    className={cn(
                      'rounded-sm border-l-2 px-2.5 py-1.5 transition-colors duration-fast ease-standard [content-visibility:auto] [contain-intrinsic-size:auto_110px]',
                      highlightPid === paragraph.pid
                        ? 'border-accent bg-accent-soft/50'
                        : 'border-transparent',
                    )}
                    onMouseEnter={() => setHoverPid(paragraph.pid)}
                    onMouseLeave={() => setHoverPid((value) => (value === paragraph.pid ? null : value))}
                    onMouseUp={(event) => handleMouseUp(event, paragraph)}
                    onClick={(event) => handleClick(event, paragraph)}
                  >
                    <p style={{ fontSize, lineHeight: READER_LINE_HEIGHT }} className="text-ink">
                      {paragraph.text}
                    </p>
                  </div>
                ))}
              </div>
            </section>
          ))}
        </div>
      </div>

      <div className="border-t border-border pt-4 lg:border-l lg:border-t-0 lg:pl-6 lg:pt-0">
        <p className="mb-2 text-[11px] font-medium uppercase tracking-[0.12em] text-ink-muted">
          译文
        </p>
        <div
          ref={rightRef}
          data-reader-column="translation"
          onScroll={() => syncScroll('right')}
          className="min-h-0 lg:max-h-[72vh] lg:overflow-y-auto lg:pl-1"
        >
          {pages.map((page) => (
            <section key={page.page_number} data-page={page.page_number} className="relative mb-8">
              <PageMarker page_number={page.page_number} />
              <div className="space-y-4">
                {page.paragraphs.map((paragraph) => {
                  const segment = translations.get(paragraph.pid);
                  const pending = pendingPids.has(paragraph.pid);
                  const error = errors[paragraph.pid] ?? null;
                  return (
                    <div
                      key={paragraph.pid}
                      data-paragraph-id={paragraph.pid}
                      data-active={highlightPid === paragraph.pid || undefined}
                      className={cn(
                        'rounded-sm border-l-2 px-2.5 py-1.5 transition-colors duration-fast ease-standard [content-visibility:auto] [contain-intrinsic-size:auto_110px]',
                        highlightPid === paragraph.pid
                          ? 'border-accent bg-accent-soft/50'
                          : 'border-transparent',
                      )}
                      onMouseEnter={() => setHoverPid(paragraph.pid)}
                      onMouseLeave={() =>
                        setHoverPid((value) => (value === paragraph.pid ? null : value))
                      }
                      onMouseUp={(event) => handleMouseUp(event, paragraph)}
                      onClick={(event) => handleClick(event, paragraph)}
                    >
                      {pending ? (
                        <div role="status" aria-label="正在翻译">
                          <Skeleton variant="paragraph" />
                        </div>
                      ) : segment ? (
                        <p
                          style={{ fontSize, lineHeight: READER_LINE_HEIGHT }}
                          className="text-ink"
                        >
                          {segment.translated_text}
                        </p>
                      ) : (
                        <div className="flex flex-wrap items-baseline gap-x-3 text-ink-muted">
                          <p
                            style={{ fontSize, lineHeight: READER_LINE_HEIGHT }}
                            className="min-w-0 flex-1"
                          >
                            {paragraph.text}
                          </p>
                          <InlineTranslateAction onTranslate={() => onTranslate(paragraph)} />
                        </div>
                      )}
                      {error ? (
                        <ErrorState
                          variant="inline"
                          className="mt-1.5"
                          title="翻译失败"
                          reason={error}
                          hint="可重试这一段；其余段落不受影响。"
                          onRetry={() => onTranslate(paragraph)}
                          retryLabel="重试这一段"
                        />
                      ) : null}
                    </div>
                  );
                })}
              </div>
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}

function PageMarker({ page_number }: { page_number: number }) {
  return (
    <div className="mb-2 flex items-center gap-2 text-[10px] text-ink-muted" aria-hidden>
      <span className="h-px flex-1 bg-border" />
      <span className="nums">p.{page_number}</span>
      <span className="h-px flex-1 bg-border" />
    </div>
  );
}
