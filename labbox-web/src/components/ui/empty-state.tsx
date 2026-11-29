import { useId, type ReactNode } from 'react';
import { Inbox, type LucideIcon } from 'lucide-react';
import { cn } from '@/lib/utils';

export type EmptyStateVariant = 'page' | 'section' | 'inline';

interface EmptyStateProps {
  icon?: LucideIcon;
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  variant?: EmptyStateVariant;
  className?: string;
}

const VARIANT_STYLES = {
  page: {
    container: 'px-6 py-16',
    icon: 32,
    title: 'text-xl',
    description: 'text-sm',
  },
  section: {
    container: 'px-6 py-10',
    icon: 28,
    title: 'text-lg',
    description: 'text-sm',
  },
  inline: {
    container: 'flex-row items-start gap-3 px-4 py-4 text-left',
    icon: 18,
    title: 'text-sm',
    description: 'text-xs',
  },
} as const;

export function EmptyState({
  icon: Icon = Inbox,
  title,
  description,
  action,
  variant = 'section',
  className,
}: EmptyStateProps) {
  const styles = VARIANT_STYLES[variant];
  const inline = variant === 'inline';
  const titleId = useId();

  return (
    <div
      role="region"
      aria-labelledby={titleId}
      className={cn(
        'flex flex-col items-center rounded-sm border border-border bg-surface text-center',
        styles.container,
        className,
      )}
    >
      <Icon
        size={styles.icon}
        strokeWidth={1.5}
        className={cn('shrink-0 text-ink-muted', inline && 'mt-0.5')}
        aria-hidden
      />
      <div className={cn('min-w-0', inline ? 'flex-1' : 'contents')}>
        <h3
          id={titleId}
          className={cn(
            'font-serif font-medium text-ink',
            styles.title,
            inline ? 'mt-0' : 'mt-4',
          )}
        >
          {title}
        </h3>
        {description ? (
          <p
            className={cn(
              'leading-relaxed text-ink-secondary',
              styles.description,
              inline ? 'mt-1' : 'mt-1.5 max-w-sm',
            )}
          >
            {description}
          </p>
        ) : null}
      </div>
      {action ? (
        <div className={cn(inline ? 'mt-0 shrink-0' : 'mt-5')}>{action}</div>
      ) : null}
    </div>
  );
}