import { useEffect } from 'react';
import { isRouteErrorResponse, Link, useRouteError } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { ErrorState } from '@/components/ui/error-state';
import { reportError } from '@/lib/sentry';

export function RouteErrorPage() {
  const error = useRouteError();

  useEffect(() => {
    if (error) reportError(error);
  }, [error]);

  let reason = '页面渲染时遇到未知错误。';
  let details: string | undefined;

  if (isRouteErrorResponse(error)) {
    reason = `路由返回 ${error.status} ${error.statusText || ''}`.trim();
    details = typeof error.data === 'string' ? error.data : JSON.stringify(error.data, null, 2);
  } else if (error instanceof Error) {
    reason = error.message || reason;
    details = error.stack;
  }

  return (
    <div className="min-h-dvh bg-bg">
      <header className="border-b border-border">
        <div className="mx-auto flex h-14 max-w-6xl items-center px-4 sm:px-6">
          <Link
            to="/"
            className="rounded-sm font-serif text-lg text-ink transition-colors duration-fast ease-standard hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
          >
            研盒 LabBox
          </Link>
        </div>
      </header>
      <main className="mx-auto w-full max-w-2xl px-4 py-12 sm:px-6">
        <ErrorState
          title="页面出错了"
          reason={reason}
          details={details}
          onRetry={() => window.location.reload()}
          retryLabel="重新加载"
        />
        <div className="mt-4">
          <Button variant="secondary" asChild>
            <Link to="/">返回首页</Link>
          </Button>
        </div>
      </main>
    </div>
  );
}