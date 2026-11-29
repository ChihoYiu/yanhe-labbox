import { MutationCache, QueryCache, QueryClient } from '@tanstack/react-query';
import { ApiCallError, isAbortError } from './errors';
import { reportError } from './sentry';

export function shouldRetryQuery(
  failureCount: number,
  error: unknown,
): boolean {
  if (isAbortError(error)) return false;
  if (!(error instanceof ApiCallError)) return failureCount < 2;
  if (!error.retryable) return false;

  const status = error.meta.http_status;
  if (status !== undefined && status >= 500) return failureCount < 1;
  return failureCount < 2;
}

export function createQueryClient(): QueryClient {
  return new QueryClient({
    queryCache: new QueryCache({
      onError: (error, query) => {
        if (isAbortError(error)) return;
        reportError(error, { kind: 'query', query_key: query.queryKey });
      },
    }),
    mutationCache: new MutationCache({
      onError: (error, _variables, _context, mutation) => {
        if (isAbortError(error)) return;
        reportError(error, {
          kind: 'mutation',
          mutation_key: mutation.options.mutationKey,
        });
      },
    }),
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        retry: shouldRetryQuery,
        refetchOnWindowFocus: false,
      },
      mutations: {
        retry: false,
      },
    },
  });
}