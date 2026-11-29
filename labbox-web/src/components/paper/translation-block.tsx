import { useMemo, useState } from 'react';
import { ChevronDown, ChevronUp, Languages } from 'lucide-react';
import type { TranslationSegment } from '@/contracts/domain';
import { ErrorState } from '@/components/ui/error-state';
import { Skeleton } from '@/components/ui/skeleton';
import { cn } from '@/lib/utils';

function AnimatedTranslation({ text, animate }: { text: string; animate: boolean }) {
  const chars = useMemo(() => Array.from(text), [text]);

  if (!animate) {
    return <p className="whitespace-pre-wrap">{text}</p>;
  }

  // 20ms/字；长段落压缩到 1.6s 以内，避免一次翻译等太久。
  const step = chars.length > 80 ? Math.min(20, 1600 / chars.length) : 20;

  return (
    <p className="whitespace-pre-wrap" aria-label={text}>
      {chars.map((char, index) => (
        <span
          key={`${index}-${char}`}
          className="reader-char"
          style={{ animationDelay: `${Math.round(index * step)}ms` }}
          aria-hidden
        >
          {char}
        </span>
      ))}
    </p>
  );
}

interface TranslationBlockProps {
  segment: TranslationSegment | undefined;
  pending: boolean;
  error: string | null;
  fresh: boolean;
  fontSize?: number;
  onRetry: () => void;
}

export function TranslationBlock({
  segment,
  pending,
  error,
  fresh,
  fontSize,
  onRetry,
}: TranslationBlockProps) {
  const [showOriginal, setShowOriginal] = useState(false);

  if (!pending && !segment && !error) return null;

  return (
    <div className="mt-3 border-l-2 border-accent bg-bg/70 py-2.5 pl-3.5 pr-2">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <Languages className="h-3 w-3 text-accent" aria-hidden />
        {segment ? (
          <button
            type="button"
            onClick={() => setShowOriginal((value) => !value)}
            aria-expanded={showOriginal}
            className="inline-flex items-center gap-1 rounded-sm text-[11px] text-ink-muted transition-colors duration-fast ease-standard hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
          >
            机器翻译 · 可对照原文
            {showOriginal ? (
              <ChevronUp className="h-3 w-3" aria-hidden />
            ) : (
              <ChevronDown className="h-3 w-3" aria-hidden />
            )}
          </button>
        ) : (
          <span className="text-[11px] text-ink-muted">
            {pending ? '正在翻译这一段…' : '翻译失败'}
          </span>
        )}
      </div>

      {pending ? (
        <div className="mt-2" role="status" aria-label="正在翻译">
          <Skeleton variant="paragraph" />
        </div>
      ) : null}

      {!pending && segment ? (
        <div
          className="mt-2 leading-[1.75] text-ink-secondary"
          style={{ fontSize: fontSize ?? 14 }}
        >
          <AnimatedTranslation text={segment.translated_text} animate={fresh} />
        </div>
      ) : null}

      {!pending && error ? (
        <ErrorState
          variant="inline"
          className="mt-2"
          title="翻译失败"
          reason={error}
          hint="可重试这一段；其余段落不受影响。"
          onRetry={onRetry}
          retryLabel="重试这一段"
        />
      ) : null}

      {showOriginal && segment ? (
        <p className="mt-2 border-t border-border pt-2 text-xs leading-relaxed text-ink-muted">
          <span className="mr-1 text-[10px] uppercase tracking-[0.12em]">原文</span>
          {segment.original_text}
        </p>
      ) : null}
    </div>
  );
}

export function InlineTranslateAction({
  onTranslate,
  className,
}: {
  onTranslate: () => void;
  className?: string;
}) {
  return (
    <button
      type="button"
      onClick={onTranslate}
      className={cn(
        'inline-flex items-center gap-1 rounded-sm text-xs text-accent transition-colors duration-fast ease-standard hover:text-accent-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring',
        className,
      )}
    >
      <Languages className="h-3 w-3" aria-hidden />
      翻译本段
    </button>
  );
}
