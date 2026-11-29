import type { ReactNode } from 'react';
import {
  Circle,
  CircleCheck,
  CircleX,
  Info,
  Loader2,
  TriangleAlert,
  type LucideIcon,
} from 'lucide-react';
import { cn } from '@/lib/utils';

export type StatusKind = 'success' | 'warn' | 'error' | 'info' | 'neutral' | 'pending';

interface StatusStyle {
  icon: LucideIcon;
  label: string;
  className: string;
  spin?: boolean;
}

const STYLES: Record<StatusKind, StatusStyle> = {
  success: {
    icon: CircleCheck,
    label: '成功',
    className: 'border-border bg-transparent text-success',
  },
  warn: {
    icon: TriangleAlert,
    label: '需注意',
    className: 'border-border bg-transparent text-warn',
  },
  error: {
    icon: CircleX,
    label: '失败',
    className: 'border-border bg-transparent text-error',
  },
  info: {
    icon: Info,
    label: '提示',
    className: 'border-border bg-transparent text-accent-ink',
  },
  neutral: {
    icon: Circle,
    label: '未开始',
    className: 'border-border bg-transparent text-ink-secondary',
  },
  pending: {
    icon: Loader2,
    label: '处理中',
    className: 'border-border bg-transparent text-accent-ink',
    spin: true,
  },
};

interface StatusBadgeProps {
  status: StatusKind;
  children?: ReactNode;
  ariaLabel?: string;
  className?: string;
}

export function StatusBadge({
  status,
  children,
  ariaLabel,
  className,
}: StatusBadgeProps) {
  const style = STYLES[status];
  const Icon = style.icon;
  const accessibleLabel =
    ariaLabel ?? (typeof children === 'string' ? children : style.label);

  return (
    <span
      aria-label={accessibleLabel}
      className={cn(
        'lab-mono inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[10px] font-medium uppercase tracking-[0.08em]',
        style.className,
        className,
      )}
    >
      <Icon
        className={cn('h-3 w-3', style.spin && 'animate-spin')}
        aria-hidden
      />
      {children ?? style.label}
    </span>
  );
}