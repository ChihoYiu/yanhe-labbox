import type { ApiErrorCode, ApiMeta, ApiResponse } from '@/contracts/api';
import { configureMock, getMockConfig } from './config';

export function mockMeta(): ApiMeta {
  const request_id =
    typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? `mock-${crypto.randomUUID()}`
      : `mock-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
  return { request_id, server_time: new Date().toISOString() };
}

export function mockOk<T>(data: T): ApiResponse<T> {
  return {
    ok: true,
    data: structuredClone(data),
    meta: mockMeta(),
  };
}

export function mockFail(
  code: ApiErrorCode,
  message: string,
  retryable = false,
): ApiResponse<never> {
  return {
    ok: false,
    error: { code, message, retryable },
    meta: mockMeta(),
  };
}

export function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

export function abortError(): Error {
  if (typeof DOMException !== 'undefined') {
    return new DOMException('请求已取消', 'AbortError');
  }
  const error = new Error('请求已取消');
  error.name = 'AbortError';
  return error;
}

/** 可中断的等待：signal 取消时立即以 AbortError 拒绝。 */
export function sleepAbortable(ms: number, signal?: AbortSignal): Promise<void> {
  if (!signal) return sleep(ms);
  if (signal.aborted) return Promise.reject(abortError());
  return new Promise((resolve, reject) => {
    const timer = window.setTimeout(() => {
      signal.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      window.clearTimeout(timer);
      reject(abortError());
    };
    signal.addEventListener('abort', onAbort, { once: true });
  });
}

export interface MockCallOptions {
  signal?: AbortSignal;
}

function randomDelay(): number {
  const { minDelayMs, maxDelayMs } = getMockConfig();
  return Math.round(minDelayMs + Math.random() * (maxDelayMs - minDelayMs));
}

const DEBUG_ERROR_MESSAGE: Partial<Record<ApiErrorCode, string>> = {
  UNAUTHORIZED: 'Mock 调试：登录状态已失效，请重新登录。',
  FORBIDDEN: 'Mock 调试：当前账号没有访问权限。',
  LLM_TIMEOUT: 'Mock 调试：模型侧等待超时。',
  INTERNAL: 'Mock 调试：服务端内部错误。',
};

/**
 * 统一 Mock 调用包装：模拟 200–1200ms 网络延迟，并按 failureRate 随机失败。
 * run 内返回 ApiResponse 时原样透传（用于 NOT_FOUND / INSUFFICIENT_EVIDENCE 等明确分支）。
 * signal 取消时以 AbortError 拒绝，模拟真实请求被中断。
 */
export async function mockCall<T>(
  run: () => T | ApiResponse<T> | Promise<T | ApiResponse<T>>,
  options: MockCallOptions = {},
): Promise<ApiResponse<T>> {
  const { signal } = options;
  const config = getMockConfig();
  await sleepAbortable(randomDelay(), signal);
  if (signal?.aborted) throw abortError();

  if (config.failureRate > 0 && Math.random() < config.failureRate) {
    return mockFail(
      'INTERNAL',
      `Mock 随机网络失败（failureRate=${config.failureRate.toFixed(2)}），请重试。`,
      true,
    );
  }

  if (config.nextError) {
    const code = config.nextError;
    configureMock({ nextError: null });
    return mockFail(
      code,
      DEBUG_ERROR_MESSAGE[code] ?? 'Mock 调试：本次请求被强制置为失败。',
      code === 'LLM_TIMEOUT' || code === 'INTERNAL',
    );
  }

  try {
    const result = await run();
    if (
      result &&
      typeof result === 'object' &&
      'ok' in result &&
      typeof (result as { ok: unknown }).ok === 'boolean'
    ) {
      return result as ApiResponse<T>;
    }
    return mockOk(result as T);
  } catch (error) {
    return mockFail(
      'INTERNAL',
      error instanceof Error ? `Mock 内部错误：${error.message}` : 'Mock 内部错误。',
      true,
    );
  }
}

export function nextId(prefix: string): string {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
}
