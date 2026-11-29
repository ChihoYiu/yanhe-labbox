import { Languages, RefreshCw } from 'lucide-react';
import type { Paper } from '@/contracts/domain';
import { StatusBadge, type StatusKind } from '@/components/ui/status-badge';
import { Tooltip } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';
import { FONT_SIZES, type ReaderView } from './reader-model';

const STATUS_MAP: Record<string, { kind: StatusKind; label: string }> = {
  completed: { kind: 'success', label: '已解析' },
  partial: { kind: 'warn', label: '部分解析' },
  processing: { kind: 'pending', label: '解析中' },
  queued: { kind: 'pending', label: '等待解析' },
  failed: { kind: 'error', label: '解析失败' },
};

const VIEW_LABELS: Record<ReaderView, string> = {
  original: '原文',
  translation: '译文',
  parallel: '并排',
  pdf: 'PDF',
};

interface ReaderToolbarProps {
  paper: Paper;
  view: ReaderView;
  availableViews: ReaderView[];
  fontSizeIndex: number;
  pageNumbers: number[];
  currentPage: number;
  reparsing: boolean;
  translatingAll: boolean;
  onViewChange: (view: ReaderView) => void;
  onFontSizeChange: (index: number) => void;
  onJump: (page: number) => void;
  onReparse: () => void;
  onTranslateAll: () => void;
}

export function ReaderToolbar({
  paper,
  view,
  availableViews,
  fontSizeIndex,
  pageNumbers,
  currentPage,
  reparsing,
  translatingAll,
  onViewChange,
  onFontSizeChange,
  onJump,
  onReparse,
  onTranslateAll,
}: ReaderToolbarProps) {
  const status = STATUS_MAP[paper.processing_status] ?? STATUS_MAP.queued;

  return (
    <header>
      <p className="lab-kicker">论文 · Paper</p>
      <h1 className="mt-3 min-w-0 max-w-4xl font-serif text-3xl leading-[1.1] tracking-[-0.03em] [overflow-wrap:anywhere] sm:text-4xl">
        {paper.title ?? '未命名论文'}
      </h1>

      <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-ink-secondary">
        <span>{paper.authors.join('、') || '作者未记录'}</span>
        <span aria-hidden>/</span>
        <span className="lab-mono text-[10px] uppercase tracking-[0.08em]">{paper.year ?? '年份未记录'}</span>
        <StatusBadge status={status.kind}>{status.label}</StatusBadge>
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2 border-y border-border py-2">
        <div
          role="group"
          aria-label="阅读视图"
          className="flex items-center gap-3"
        >
          {availableViews.map((item) => (
            <button
              key={item}
              type="button"
              aria-pressed={view === item}
              onClick={() => onViewChange(item)}
              className={cn(
                'relative h-7 text-[11px] transition-colors duration-fast ease-out',
                'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring',
                view === item
                  ? 'font-medium text-ink'
                  : 'text-ink-secondary hover:text-ink',
              )}
            >
              {VIEW_LABELS[item]}
              {view === item ? (
                <span className="absolute inset-x-0 -bottom-[9px] h-0.5 bg-accent" aria-hidden />
              ) : null}
            </button>
          ))}
        </div>

        <span className="hidden h-4 w-px bg-border sm:block" aria-hidden />

        <div
          role="group"
          aria-label="正文字号"
          className="flex items-center gap-2"
        >
          {FONT_SIZES.map((item, index) => (
            <button
              key={item.label}
              type="button"
              aria-pressed={fontSizeIndex === index}
              aria-label={`正文字号：${item.label}`}
              onClick={() => onFontSizeChange(index)}
              className={cn(
                'h-7 px-1 text-[11px] transition-colors duration-fast ease-out',
                'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring',
                fontSizeIndex === index
                  ? 'font-medium text-accent-ink underline underline-offset-4'
                  : 'text-ink-secondary hover:text-ink',
              )}
            >
              {item.label}
            </button>
          ))}
        </div>

        {pageNumbers.length > 0 ? (
          <label className="inline-flex items-center gap-1.5 text-[11px] text-ink-secondary">
            <span className="lab-mono text-[9px] uppercase tracking-[0.1em] text-ink-muted">页码</span>
            <select
              value={currentPage}
              onChange={(event) => onJump(Number(event.target.value))}
              aria-label="跳转到页码"
              className="h-7 rounded-sm border border-border bg-surface px-1.5 text-[11px] text-ink transition-colors duration-fast ease-out hover:border-ink-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent-ring"
            >
              {pageNumbers.map((page) => (
                <option key={page} value={page}>
                  第 {page} 页
                </option>
              ))}
            </select>
          </label>
        ) : null}

        <span className="lab-mono ml-auto hidden text-[9px] uppercase tracking-[0.1em] text-ink-muted sm:inline">
          {view === 'pdf' ? 'Render · current ±1' : 'Measure · 68ch'}
        </span>
        <button
          type="button"
          onClick={onTranslateAll}
          disabled={translatingAll}
          className="inline-flex h-7 items-center gap-1 rounded-sm border border-border px-2 text-[11px] text-ink-secondary transition-colors duration-fast ease-out hover:border-ink-muted hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring disabled:pointer-events-none disabled:opacity-50"
        >
          <Languages
            className={cn('h-3 w-3', translatingAll && 'animate-pulse')}
            aria-hidden
          />
          {translatingAll ? '翻译中…' : '翻译全文'}
        </button>
        <Tooltip label="重新解析正文" side="top">
          <button
            type="button"
            aria-label="重新解析正文"
            disabled={reparsing}
            onClick={onReparse}
            className="inline-flex h-7 w-7 items-center justify-center rounded-sm text-ink-secondary transition-colors duration-fast ease-out hover:bg-paper-3 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring disabled:pointer-events-none disabled:opacity-50"
          >
            <RefreshCw className={cn('h-3.5 w-3.5', reparsing && 'animate-spin')} aria-hidden />
          </button>
        </Tooltip>
      </div>
    </header>
  );
}
