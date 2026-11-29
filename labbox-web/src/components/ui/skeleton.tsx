import type { HTMLAttributes } from 'react';
import { cn } from '@/lib/utils';

export type SkeletonVariant =
  | 'card'
  | 'table-row'
  | 'paragraph'
  | 'message'
  | 'chart'
  | 'stat-block';

interface SkeletonProps extends HTMLAttributes<HTMLDivElement> {
  variant?: SkeletonVariant;
}

const LINE_WIDTHS = ['w-full', 'w-[92%]', 'w-[76%]'] as const;

function Bar({ className }: { className?: string }) {
  return <div className={cn('skeleton h-3 rounded-sm', className)} />;
}

function VariantShape({ variant }: { variant: SkeletonVariant }) {
  if (variant === 'table-row') {
    return (
      <div className="flex items-center gap-3 rounded-md border border-border bg-surface px-3 py-2.5">
        <div className="skeleton h-4 w-4 shrink-0 rounded-sm" />
        <Bar className="min-w-0 flex-1" />
        <Bar className="w-12 shrink-0" />
      </div>
    );
  }

  if (variant === 'paragraph') {
    return (
      <div className="space-y-2">
        {LINE_WIDTHS.map((width) => (
          <Bar key={width} className={width} />
        ))}
      </div>
    );
  }

  if (variant === 'message') {
    return (
      <div className="space-y-2 rounded-md border border-border bg-surface px-3.5 py-3">
        <Bar className="w-24" />
        <Bar className="w-[88%]" />
      </div>
    );
  }

  if (variant === 'chart') {
    return (
      <div className="rounded-lg border border-border bg-surface p-3">
        <div className="skeleton h-3 w-20 rounded-sm" />
        <div className="skeleton mt-3 h-32 w-full rounded-md" />
      </div>
    );
  }

  if (variant === 'stat-block') {
    return (
      <div className="rounded-lg border border-border bg-surface px-3 py-3">
        <div className="skeleton h-3 w-16 rounded-sm" />
        <div className="skeleton mt-2 h-6 w-24 rounded-sm" />
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-border bg-surface p-4">
      <Bar className="w-2/5" />
      <Bar className="mt-3 w-full" />
      <Bar className="mt-2 w-4/5" />
      <Bar className="mt-4 w-1/3" />
    </div>
  );
}

export function Skeleton({
  variant,
  className,
  ...props
}: SkeletonProps) {
  if (!variant) {
    return (
      <div
        aria-hidden
        aria-busy="true"
        className={cn('skeleton rounded-sm', className)}
        {...props}
      />
    );
  }

  return (
    <div aria-hidden aria-busy="true" className={cn('min-w-0', className)} {...props}>
      <VariantShape variant={variant} />
    </div>
  );
}