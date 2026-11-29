import { useRef } from 'react';
import { createPortal } from 'react-dom';
import { AnimatePresence, motion } from 'framer-motion';
import type { Evidence, Paper } from '@/contracts/domain';
import { Skeleton } from '@/components/ui/skeleton';
import { EASE_STANDARD } from '@/lib/motion';
import { EVIDENCE_COPY } from '@/lib/copy/evidence';

export interface EvidencePreviewProps {
  open: boolean;
  anchor: DOMRect | null;
  span: Evidence | undefined;
  paper: Paper | undefined;
  fallbackQuote?: string;
  loading: boolean;
  missing: boolean;
  onMouseEnter: () => void;
  onMouseLeave: () => void;
}

const WIDTH = 320;

function pageLabel(span: Evidence | undefined): string {
  if (!span?.page_start) return '页码未知';
  if (span.page_end && span.page_end !== span.page_start) {
    return `第 ${span.page_start}–${span.page_end} 页`;
  }
  return `第 ${span.page_start} 页`;
}

export function EvidencePreview({
  open,
  anchor,
  span,
  paper,
  fallbackQuote,
  loading,
  missing,
  onMouseEnter,
  onMouseLeave,
}: EvidencePreviewProps) {
  const ref = useRef<HTMLDivElement>(null);
  if (!anchor) return createPortal(<AnimatePresence />, document.body);

  const viewportWidth = typeof window === 'undefined' ? WIDTH : window.innerWidth;
  const viewportHeight = typeof window === 'undefined' ? 800 : window.innerHeight;
  const left = Math.max(8, Math.min(anchor.left, viewportWidth - WIDTH - 8));
  const below = anchor.bottom + 8;
  const placeAbove = below + 220 > viewportHeight;
  const top = placeAbove ? Math.max(8, anchor.top - 8) : below;
  const transform = placeAbove ? 'translateY(-100%)' : undefined;

  const quote = span?.text ?? fallbackQuote ?? '';
  const title = paper?.title ?? '未知论文';

  return createPortal(
    <AnimatePresence>
      {open ? (
        <motion.div
          ref={ref}
          role="tooltip"
          aria-label="引用预览"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.15, ease: EASE_STANDARD }}
          style={{ position: 'fixed', top, left, transform }}
          className="z-[65] w-80 rounded-md border border-border bg-surface p-3 shadow-sm"
          onMouseEnter={onMouseEnter}
          onMouseLeave={onMouseLeave}
        >
          <p className="truncate font-serif text-sm text-ink" title={title}>
            {title}
          </p>
          <p className="mt-0.5 text-[11px] text-ink-muted nums">{pageLabel(span)}</p>

          {loading ? (
            <div className="mt-2" role="status" aria-label={EVIDENCE_COPY.preview.loading}>
              <Skeleton variant="paragraph" />
            </div>
          ) : (
            <>
              <p className="mt-2 line-clamp-3 text-xs leading-relaxed text-ink-secondary">
                {quote || '暂无引用原文'}
              </p>
              {span?.translated_text ? (
                <details className="mt-2 border-t border-border pt-2">
                  <summary className="cursor-pointer text-[11px] text-ink-muted hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring">
                    译文
                  </summary>
                  <p className="mt-1 line-clamp-3 text-xs leading-relaxed text-ink-secondary">
                    {span.translated_text}
                  </p>
                </details>
              ) : null}
              {missing ? (
                <p className="mt-2 text-[11px] text-ink-muted">
                  {EVIDENCE_COPY.preview.notFound}
                </p>
              ) : null}
            </>
          )}
        </motion.div>
      ) : null}
    </AnimatePresence>,
    document.body,
  );
}
