import { Skeleton } from '@/components/ui/skeleton';

export function RouteFallback() {
  return (
    <div
      role="status"
      aria-live="polite"
      aria-label="页面加载中"
      className="mx-auto w-full max-w-4xl px-4 py-8 sm:px-6"
    >
      <Skeleton className="h-3 w-16" />
      <Skeleton className="mt-3 h-8 w-2/3" />
      <Skeleton className="mt-2 h-3 w-1/3" />
      <Skeleton className="mt-6" variant="chart" />
      <Skeleton className="mt-4" variant="paragraph" />
      <Skeleton className="mt-2" variant="paragraph" />
    </div>
  );
}
