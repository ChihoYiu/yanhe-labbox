import type { ReactNode } from 'react';
import { Skeleton } from '@/components/ui/skeleton';
import { cn } from '@/lib/utils';

export function WorkspacePage({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        'mx-auto w-full max-w-4xl px-5 py-8 sm:px-8 lg:px-10 lg:py-10',
        className,
      )}
    >
      <span
        className="lab-spectrum-line mb-6 block h-0.5 w-12 opacity-90"
        aria-hidden
      />
      {children}
    </div>
  );
}

export function DetailSkeleton() {
  return (
    <WorkspacePage>
      <Skeleton className="h-3 w-20" />
      <Skeleton className="mt-4 h-8 w-4/5" />
      <Skeleton className="mt-3 h-3 w-1/2" />
      <Skeleton className="mt-8 h-4 w-24" />
      <Skeleton className="mt-3" variant="paragraph" />
      <Skeleton className="mt-3" variant="chart" />
    </WorkspacePage>
  );
}

export function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  }).format(date);
}

export function formatDateTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat('zh-CN', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date);
}