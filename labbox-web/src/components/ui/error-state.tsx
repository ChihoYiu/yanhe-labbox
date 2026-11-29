import type { ReactNode } from 'react';
import { AlertTriangle, ChevronDown, RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { getErrorCopy } from '@/lib/copy/error-codes';
import { useDemoMode } from '@/hooks/use-demo-mode';
import { cn } from '@/lib/utils';

export type ErrorStateVariant = 'card' | 'full' | 'inline';

interface ErrorStateProps {
  variant?: ErrorStateVariant;
  code?: string | null;
  title?: string;
  reason?: ReactNode;
  hint?: ReactNode;
  details?: string;
  onRetry?: () => void;
  retryable?: boolean;
  retrying?: boolean;
  retryLabel?: string;
  className?: string;
}

const VARIANT_STYLES = {
  card: {
    container: 'rounded-sm px-4 py-4',
    icon: 18,
    title: 'text-sm',
    gap: 'gap-2.5',
  },
  full: {
    container: 'rounded-sm px-6 py-8',
    icon: 22,
    title: 'text-lg',
    gap: 'gap-3',
  },
  inline: {
    container: 'rounded-sm border-l-2 px-3 py-2',
    icon: 15,
    title: 'text-xs',
    gap: 'gap-2',
  },
} as const;

export function ErrorState({
  variant = 'card',
  code,
  title,
  reason,
  hint,
  details,
  onRetry,
  retryable = true,
  retrying = false,
  retryLabel = '重试',
  className,
}: ErrorStateProps) {
  const copy = getErrorCopy(code);
  const demoMode = useDemoMode();
  const resolvedTitle = title ?? copy?.title ?? '加载失败';
  const resolvedReason = reason ?? copy?.message ?? '请求没有完成，请稍后重试。';
  const resolvedHint =
    hint ?? copy?.hint ?? '请检查网络后重试；如果持续失败，请把详情发给成员 B。';
  const styles = VARIANT_STYLES[variant];
  const showRetry = Boolean(onRetry) && retryable;
  const hasDetails = !demoMode && Boolean(code || details);

  return (
    <div
      role="alert"
      aria-atomic="true"
      className={cn(
        'border border-error-border bg-surface',
        styles.container,
        className,
      )}
    >
      <div className={cn('flex items-start', styles.gap)}>
        <AlertTriangle
          size={styles.icon}
          strokeWidth={1.5}
          className="mt-0.5 shrink-0 text-error"
          aria-hidden
        />
        <div className="min-w-0 flex-1">
          <h3 className={cn('font-serif font-medium text-ink', styles.title)}>{resolvedTitle}</h3>
          <p className="mt-1 text-sm leading-relaxed text-ink-secondary">
            {resolvedReason}
          </p>
          <p className="mt-1 text-xs leading-relaxed text-ink-muted">
            {resolvedHint}
          </p>

          {showRetry ? (
            <Button
              variant="secondary"
              size="sm"
              className="mt-3"
              onClick={onRetry}
              loading={retrying}
            >
              {!retrying ? <RefreshCw className="h-3.5 w-3.5" aria-hidden /> : null}
              {retryLabel}
            </Button>
          ) : null}

          {hasDetails ? (
            <details className="group mt-3 border-t border-border pt-2.5">
              <summary className="flex cursor-pointer list-none items-center gap-1 rounded-sm text-xs text-ink-muted transition-colors duration-fast ease-standard hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring">
                {code ? '查看错误码与详情' : '查看详情'}
                <ChevronDown
                  className="h-3.5 w-3.5 transition-transform duration-base ease-standard group-open:rotate-180"
                  aria-hidden
                />
              </summary>
              <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap break-words rounded-sm bg-bg p-3 text-xs leading-relaxed text-ink-secondary">
                {code ? `错误码：${code}` : ''}
                {code && details ? '\n' : ''}
                {details ?? ''}
              </pre>
            </details>
          ) : null}
        </div>
      </div>
    </div>
  );
}