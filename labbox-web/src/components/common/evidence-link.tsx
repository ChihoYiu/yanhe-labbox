import { useEffect, useRef, useState } from 'react';
import { Loader2 } from 'lucide-react';
import { useEvidenceJump } from '@/hooks/use-evidence-jump';
import { useShortcut } from '@/hooks/use-shortcuts';
import { EVIDENCE_COPY } from '@/lib/copy/evidence';
import { cn } from '@/lib/utils';
import { EvidencePreview } from './evidence-preview';

export type EvidenceLinkVariant = 'citation' | 'badge' | 'inline';

/**
 * 通用集成点（本步均未接线）：
 * - P9 qa-answer-view：variant="citation"
 * - P8 实验卡片 evidence_ids：variant="badge"
 * - P14 analysis-view：variant="inline"（TODO 已留在 analysis-view.tsx）
 */
export interface EvidenceLinkProps {
  evidence_id: string;
  fallback_quote?: string;
  variant: EvidenceLinkVariant;
  label?: string;
}

export function EvidenceLink({
  evidence_id,
  fallback_quote,
  variant,
  label,
}: EvidenceLinkProps) {
  const { jump, isLoading, error, span, paper, sourceMissing } = useEvidenceJump({
    evidence_id,
    hint: { quote: fallback_quote },
  });
  const anchorRef = useRef<HTMLSpanElement>(null);
  const closeTimer = useRef<number | null>(null);
  const [open, setOpen] = useState(false);
  const [anchor, setAnchor] = useState<DOMRect | null>(null);

  const missing = sourceMissing || (Boolean(error) && !span);
  const page = span?.page_start ?? null;
  const ariaLabel =
    variant === 'badge'
      ? Number.isFinite(Number(label ?? 1))
        ? EVIDENCE_COPY.badge.ariaLabel(Number(label ?? 1))
        : EVIDENCE_COPY.badge.customAriaLabel(label ?? '')
      : page
        ? EVIDENCE_COPY.link.ariaLabel(page)
        : '查看引用';

  const clearCloseTimer = () => {
    if (closeTimer.current !== null) {
      window.clearTimeout(closeTimer.current);
      closeTimer.current = null;
    }
  };

  const showPreview = () => {
    clearCloseTimer();
    const rect = anchorRef.current?.getBoundingClientRect();
    if (rect) {
      setAnchor(rect);
      setOpen(true);
    }
  };

  const scheduleClose = () => {
    clearCloseTimer();
    closeTimer.current = window.setTimeout(() => setOpen(false), 100);
  };

  useEffect(() => {
    if (!open) return;
    const onScroll = () => setOpen(false);
    window.addEventListener('scroll', onScroll, true);
    return () => {
      window.removeEventListener('scroll', onScroll, true);
    };
  }, [open]);

  useShortcut('escape', () => setOpen(false), { enabled: open });

  useEffect(() => () => clearCloseTimer(), []);

  const quote = span?.text ?? fallback_quote ?? '';
  const title = paper?.title ?? '未知论文';
  const pageText = page
    ? span?.page_end && span.page_end !== page
      ? `第 ${page}–${span.page_end} 页`
      : `第 ${page} 页`
    : '页码未知';

  const buttonClasses = cn(
    'transition-colors duration-fast ease-standard',
    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring focus-visible:ring-offset-2 focus-visible:ring-offset-bg',
    'disabled:pointer-events-none disabled:opacity-50',
    variant === 'badge' &&
      'inline-flex h-5 min-w-5 items-center justify-center rounded-sm border border-border px-1 text-[10px] text-ink-secondary nums hover:border-accent hover:bg-accent-soft hover:text-accent',
    variant === 'inline' &&
      'rounded-sm text-xs text-accent underline-offset-2 hover:underline',
    variant === 'citation' &&
      'w-full max-w-full rounded-sm border border-border bg-surface px-3 py-2 text-left hover:border-ink-muted',
    missing && 'text-ink-muted',
  );

  return (
    <span
      ref={anchorRef}
      className={cn('inline-flex max-w-full', variant === 'citation' && 'w-full')}
      onMouseEnter={showPreview}
      onMouseLeave={scheduleClose}
      onFocus={showPreview}
      onBlur={scheduleClose}
    >
      <button
        type="button"
        onClick={jump}
        aria-label={ariaLabel}
        aria-busy={isLoading || undefined}
        disabled={isLoading}
        className={buttonClasses}
      >
        {variant === 'badge' ? (
          isLoading ? (
            <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
          ) : (
            <span aria-hidden>{label ?? '•'}</span>
          )
        ) : variant === 'inline' ? (
          <span className="inline-flex items-center gap-1">
            {isLoading ? <Loader2 className="h-3 w-3 animate-spin" aria-hidden /> : null}
            {label ?? (page ? `第 ${page} 页` : '引用')}
          </span>
        ) : (
          <span className="block min-w-0">
            <span className="block truncate font-serif text-sm text-ink" title={title}>
              {title}
            </span>
            <span className="mt-0.5 block text-[11px] text-ink-muted nums">
              {pageText}
            </span>
            <span className="mt-1 line-clamp-2 text-xs leading-relaxed text-ink-secondary">
              {quote || (missing ? EVIDENCE_COPY.preview.notFound : '暂无引用原文')}
            </span>
          </span>
        )}
      </button>

      <EvidencePreview
        open={open}
        anchor={anchor}
        span={span}
        paper={paper}
        fallbackQuote={fallback_quote}
        loading={isLoading}
        missing={missing}
        onMouseEnter={showPreview}
        onMouseLeave={scheduleClose}
      />
    </span>
  );
}
