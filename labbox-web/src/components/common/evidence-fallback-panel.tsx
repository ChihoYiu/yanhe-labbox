import { X } from 'lucide-react';
import { EVIDENCE_COPY } from '@/lib/copy/evidence';
import type { EvidenceLandingHint } from '@/hooks/use-evidence-jump';

export function EvidenceFallbackPanel({
  quote,
  hint,
  onClose,
}: {
  quote: string;
  hint: EvidenceLandingHint;
  onClose: () => void;
}) {
  return (
    <div
      role="status"
      className="fixed bottom-20 left-1/2 z-40 w-[min(560px,calc(100vw-2rem))] -translate-x-1/2 rounded-md border border-border bg-surface p-3.5 shadow-md"
    >
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <p className="text-xs font-medium text-ink">
            {hint === 'crossPage'
              ? EVIDENCE_COPY.jump.crossPageHint
              : EVIDENCE_COPY.jump.cannotLocate}
          </p>
          <p className="mt-1.5 max-h-24 overflow-y-auto whitespace-pre-wrap text-xs leading-relaxed text-ink-secondary">
            {quote || '暂无引用原文'}
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="关闭引用提示"
          className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-sm text-ink-muted transition-colors duration-fast ease-standard hover:bg-bg hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
        >
          <X className="h-3 w-3" aria-hidden />
        </button>
      </div>
    </div>
  );
}
