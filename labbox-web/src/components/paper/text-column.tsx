import { useEffect, useRef, useState, type MouseEvent } from 'react';
import type { TranslationSegment } from '@/contracts/domain';
import { ErrorState } from '@/components/ui/error-state';
import { Skeleton } from '@/components/ui/skeleton';
import { cn } from '@/lib/utils';
import {
  READER_LINE_HEIGHT,
  type ReaderPage,
  type ReaderParagraph,
} from './reader-model';
import { InlineTranslateAction, TranslationBlock } from './translation-block';

export interface ReaderJump {
  page: number;
  nonce: number;
}

interface ColumnProps {
  pages: ReaderPage[];
  fontSize: number;
  translations: Map<string, TranslationSegment>;
  pendingPids: ReadonlySet<string>;
  errors: Record<string, string>;
  freshPids: ReadonlySet<string>;
  expandedPids: ReadonlySet<string>;
  activePid: string | null;
  jumpTo: ReaderJump | null;
  onSelect: (paragraph: ReaderParagraph, element: HTMLElement) => void;
  onTranslate: (paragraph: ReaderParagraph) => void;
}

const PAGE_LABEL_CLASS =
  'pointer-events-none absolute -left-12 top-0 hidden items-center gap-1.5 text-[11px] text-ink-muted lg:flex';

function selectionTextWithin(element: HTMLElement): string {
  const selection = window.getSelection();
  if (!selection || selection.isCollapsed) return '';
  const text = selection.toString().trim();
  if (!text) return '';
  try {
    const range = selection.getRangeAt(0);
    if (!element.contains(range.commonAncestorContainer)) return '';
  } catch {
    return '';
  }
  return text;
}

function useJumpEffect(
  jumpTo: ReaderJump | null,
  rootRef: React.RefObject<HTMLElement | null>,
) {
  useEffect(() => {
    if (!jumpTo) return;
    const target = rootRef.current?.querySelector<HTMLElement>(
      `[data-page="${jumpTo.page}"]`,
    );
    if (!target) return;
    target.scrollIntoView({
      behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches
        ? 'auto'
        : 'smooth',
      block: 'start',
    });
  }, [jumpTo, rootRef]);
}

export function OriginalColumn({
  pages,
  fontSize,
  translations,
  pendingPids,
  errors,
  freshPids,
  expandedPids,
  activePid,
  jumpTo,
  onSelect,
  onTranslate,
}: ColumnProps) {
  const rootRef = useRef<HTMLDivElement>(null);
  const lastSelectionRef = useRef(0);
  useJumpEffect(jumpTo, rootRef);

  function handleMouseUp(event: MouseEvent<HTMLParagraphElement>, paragraph: ReaderParagraph) {
    const element = event.currentTarget;
    if (selectionTextWithin(element)) {
      lastSelectionRef.current = Date.now();
      onSelect(paragraph, element);
    }
  }

  function handleClick(event: MouseEvent<HTMLParagraphElement>, paragraph: ReaderParagraph) {
    if (Date.now() - lastSelectionRef.current < 300) return;
    onSelect(paragraph, event.currentTarget);
  }

  return (
    <div ref={rootRef} className="mx-auto w-full max-w-[68ch]">
      {pages.map((page) => (
        <section key={page.page_number} data-page={page.page_number} className="relative mb-9">
          <span className={PAGE_LABEL_CLASS} aria-hidden>
            <span className="h-3.5 w-px bg-border" />
            <span className="nums">p.{page.page_number}</span>
          </span>
          <div className="space-y-5">
            {page.paragraphs.map((paragraph) => {
              const segment = translations.get(paragraph.pid);
              const pending = pendingPids.has(paragraph.pid);
              const error = errors[paragraph.pid] ?? null;
              const expanded = pending || Boolean(error) || expandedPids.has(paragraph.pid);
              return (
                <article
                  key={paragraph.pid}
                  data-paragraph-id={paragraph.pid}
                  data-active={activePid === paragraph.pid || undefined}
                  className={cn(
                    'rounded-sm px-2 py-1.5 -mx-2 transition-colors duration-fast ease-standard [content-visibility:auto] [contain-intrinsic-size:auto_120px]',
                    activePid === paragraph.pid && 'bg-accent-soft/50',
                  )}
                >
                  <p
                    style={{ fontSize, lineHeight: READER_LINE_HEIGHT }}
                    className="text-ink"
                    onMouseUp={(event) => handleMouseUp(event, paragraph)}
                    onClick={(event) => handleClick(event, paragraph)}
                  >
                    {paragraph.text}
                  </p>
                  <TranslationBlock
                    segment={expanded ? segment : undefined}
                    pending={pending}
                    error={error}
                    fresh={freshPids.has(paragraph.pid)}
                    fontSize={fontSize}
                    onRetry={() => onTranslate(paragraph)}
                  />
                </article>
              );
            })}
          </div>
        </section>
      ))}
    </div>
  );
}

export function TranslationColumn({
  pages,
  fontSize,
  translations,
  pendingPids,
  errors,
  expandedPids,
  activePid,
  jumpTo,
  onSelect,
  onTranslate,
}: ColumnProps) {
  const rootRef = useRef<HTMLDivElement>(null);
  useJumpEffect(jumpTo, rootRef);

  return (
    <div ref={rootRef} className="mx-auto w-full max-w-[68ch]">
      {pages.map((page) => (
        <section key={page.page_number} data-page={page.page_number} className="relative mb-9">
          <span className={PAGE_LABEL_CLASS} aria-hidden>
            <span className="h-3.5 w-px bg-border" />
            <span className="nums">p.{page.page_number}</span>
          </span>
          <div className="space-y-5">
            {page.paragraphs.map((paragraph) => (
              <TranslationRow
                key={paragraph.pid}
                paragraph={paragraph}
                fontSize={fontSize}
                segment={translations.get(paragraph.pid)}
                pending={pendingPids.has(paragraph.pid)}
                error={errors[paragraph.pid] ?? null}
                active={activePid === paragraph.pid}
                showInlineOriginal={expandedPids.has(paragraph.pid)}
                onSelect={onSelect}
                onTranslate={onTranslate}
              />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

function TranslationRow({
  paragraph,
  fontSize,
  segment,
  pending,
  error,
  active,
  showInlineOriginal,
  onSelect,
  onTranslate,
}: {
  paragraph: ReaderParagraph;
  fontSize: number;
  segment: TranslationSegment | undefined;
  pending: boolean;
  error: string | null;
  active: boolean;
  showInlineOriginal: boolean;
  onSelect: ColumnProps['onSelect'];
  onTranslate: ColumnProps['onTranslate'];
}) {
  const [showOriginal, setShowOriginal] = useState(false);
  const lastSelectionRef = useRef(0);
  const originalVisible = showOriginal || showInlineOriginal;

  function handleRowMouseUp(event: MouseEvent<HTMLElement>) {
    if (selectionTextWithin(event.currentTarget)) {
      lastSelectionRef.current = Date.now();
      onSelect(paragraph, event.currentTarget);
    }
  }

  function handleRowClick(event: MouseEvent<HTMLElement>) {
    if (Date.now() - lastSelectionRef.current < 300) return;
    if ((event.target as HTMLElement).closest('button, a, select, input')) return;
    onSelect(paragraph, event.currentTarget);
  }

  return (
    <article
      data-paragraph-id={paragraph.pid}
      data-active={active || undefined}
      className={cn(
        'rounded-sm px-2 py-1.5 -mx-2 transition-colors duration-fast ease-standard [content-visibility:auto] [contain-intrinsic-size:auto_120px]',
        active && 'bg-accent-soft/50',
      )}
      onMouseUp={handleRowMouseUp}
      onClick={handleRowClick}
    >
      {pending ? (
        <div role="status" aria-label="正在翻译">
          <Skeleton variant="paragraph" />
        </div>
      ) : segment ? (
        <p style={{ fontSize, lineHeight: READER_LINE_HEIGHT }} className="text-ink">
          {segment.translated_text}
        </p>
      ) : (
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-ink-muted">
          <p style={{ fontSize, lineHeight: READER_LINE_HEIGHT }} className="min-w-0 flex-1">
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

      {segment ? (
        <div className="mt-1">
          <button
            type="button"
            onClick={() => setShowOriginal((value) => !value)}
            aria-expanded={originalVisible}
            className="rounded-sm text-[11px] text-ink-muted transition-colors duration-fast ease-standard hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
          >
            {originalVisible ? '收起原文' : '对照原文'}
          </button>
          {originalVisible ? (
            <p className="mt-1.5 border-l-2 border-border pl-3 text-xs leading-relaxed text-ink-muted">
              {paragraph.text}
            </p>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}
