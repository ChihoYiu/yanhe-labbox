import type { ApiErrorBody, ApiMeta, ApiResponse } from '@/contracts/api';

export class ApiCallError extends Error {
  readonly code: ApiErrorBody['code'];
  readonly retryable: boolean;
  readonly meta: ApiMeta;

  constructor(error: ApiErrorBody, meta: ApiMeta) {
    super(error.message);
    this.name = 'ApiCallError';
    this.code = error.code;
    this.retryable = error.retryable;
    this.meta = meta;
  }
}

/** 把 ApiResponse 解包成数据；失败时抛出 ApiCallError，交给 React Query 处理。 */
export function unwrap<T>(response: ApiResponse<T>): T {
  if (response.ok) return response.data;
  throw new ApiCallError(response.error, response.meta);
}

export function isAbortError(error: unknown): boolean {
  return (
    (error instanceof DOMException && error.name === 'AbortError') ||
    (error instanceof Error && error.name === 'AbortError')
  );
}

export function errorMessage(
  error: unknown,
  fallback = '请求失败，请稍后重试。',
): string {
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}