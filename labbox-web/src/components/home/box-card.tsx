import { Link } from 'react-router-dom';
import { ArrowUpRight } from 'lucide-react';
import type { Box } from '@/contracts/domain';
import { formatRelativeTime } from '@/lib/utils';

interface BoxCardProps {
  box: Box;
  lastOpenedAt?: string;
  index?: number;
}

export function BoxCard({ box, lastOpenedAt, index }: BoxCardProps) {
  const date = lastOpenedAt ?? box.updated_at;
  const tone = `var(--spectrum-${(((index ?? 1) - 1) % 5) + 1})`;

  return (
    <Link
      to={`/box/${box.id}`}
      className="lab-lift group relative grid min-w-0 grid-cols-[2.5rem_minmax(0,1fr)_auto] items-start gap-3 overflow-hidden border-b border-border py-5 pl-3 transition-colors duration-fast ease-out hover:bg-paper-2/70 hover:border-ink-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring focus-visible:ring-offset-4 focus-visible:ring-offset-bg"
    >
      <span
        className="absolute inset-y-0 left-0 w-[2px] origin-top scale-y-0 transition-transform duration-500 ease-out group-hover:scale-y-100"
        style={{ background: tone }}
        aria-hidden
      />

      <span className="flex items-start gap-2 pt-1">
        <span
          className="mt-[3px] h-1.5 w-1.5 shrink-0 rotate-45 transition-transform duration-500 ease-out group-hover:rotate-[135deg]"
          style={{ background: tone }}
          aria-hidden
        />
        <span className="lab-mono text-[11px] text-ink-muted">
          {index ? String(index).padStart(2, '0') : '—'}
        </span>
      </span>

      <div className="min-w-0">
        <h3 className="truncate font-serif text-xl leading-snug tracking-[-0.02em] text-ink transition-colors duration-fast ease-out group-hover:text-accent-ink">
          {box.name}
        </h3>
        <p className="mt-1.5 line-clamp-2 max-w-[52ch] text-sm leading-6 text-ink-secondary">
          {box.description || '还没有简介。'}
        </p>

        <div className="lab-mono mt-3 flex flex-wrap items-center gap-x-2 gap-y-1 text-[10px] uppercase tracking-[0.08em] text-ink-muted">
          <span className="inline-flex items-center gap-1">
            <span className="h-1 w-1 bg-[var(--spectrum-1)]" aria-hidden />
            论文 {box.paper_ids.length}
          </span>
          <span aria-hidden>/</span>
          <span className="inline-flex items-center gap-1">
            <span className="h-1 w-1 bg-[var(--spectrum-2)]" aria-hidden />
            数据 {box.dataset_ids.length}
          </span>
          <span aria-hidden>/</span>
          <span className="inline-flex items-center gap-1">
            <span className="h-1 w-1 bg-[var(--spectrum-3)]" aria-hidden />
            分析 {box.analysis_ids.length}
          </span>
          <span aria-hidden>/</span>
          <time dateTime={date}>{formatRelativeTime(date)}</time>
        </div>
      </div>

      <ArrowUpRight
        className="mt-1 h-3.5 w-3.5 shrink-0 text-ink-muted transition-[transform,color] duration-fast ease-out group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-accent-ink"
        aria-hidden
      />
    </Link>
  );
}
