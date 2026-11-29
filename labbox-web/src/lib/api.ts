import { API_BASE_URL } from '@/config/env';
import type { ApiErrorCode, ApiMeta, ApiResponse } from '@/contracts/api';
import { getErrorCopy } from './copy/error-codes';

export const API_TIMEOUTS = {
  default: 30_000,
  qa: 60_000,
  long: 300_000,
} as const;

export type HttpMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

export interface ApiRequestOptions {
  method?: HttpMethod;
  body?: unknown;
  headers?: HeadersInit;
  signal?: AbortSignal;
  timeoutMs?: number;
  query?: Record<string, string | number | boolean | null | undefined>;
}

const AUTH_TOKEN_KEY = 'labbox.auth.token';

/**
 * 当前工作台盒子。盒子内资源按全局 id 读取时，后端用 X-Box-Id 复核归属，
 * 避免拿着 A 盒的 paper_id 在 B 盒上下文里读到内容。
 */
let activeBoxId: string | null = null;

export function setActiveBoxId(box_id: string | null): void {
  activeBoxId = box_id;
}

export function getActiveBoxId(): string | null {
  return activeBoxId;
}

function createRequestId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) {
    return crypto.randomUUID();
  }
  return `req-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

function authHeaders(): Record<string, string> {
  try {
    const token = localStorage.getItem(AUTH_TOKEN_KEY);
    return token ? { Authorization: `Bearer ${token}` } : {};
  } catch {
    return {};
  }
}

/** For binary requests (PDF blobs) that cannot go through apiFetch's JSON handling. */
export function getAuthHeaders(): Record<string, string> {
  return authHeaders();
}

function buildUrl(path: string, query?: ApiRequestOptions['query']): string {
  const base = API_BASE_URL.replace(/\/+$/, '');
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  const url = new URL(`${base}${normalizedPath}`);
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null) {
        url.searchParams.set(key, String(value));
      }
    }
  }
  return url.toString();
}

function metaOf(
  request_id: string,
  payload?: unknown,
  http_status?: number,
): ApiMeta {
  let meta: ApiMeta = { request_id, server_time: new Date().toISOString() };

  if (payload && typeof payload === 'object') {
    const candidate = payload as {
      meta?: unknown;
      request_id?: unknown;
      server_time?: unknown;
    };
    if (
      candidate.meta &&
      typeof candidate.meta === 'object' &&
      typeof (candidate.meta as ApiMeta).request_id === 'string'
    ) {
      const nested = candidate.meta as ApiMeta;
      meta = {
        request_id: nested.request_id,
        server_time:
          typeof nested.server_time === 'string'
            ? nested.server_time
            : meta.server_time,
      };
    } else if (typeof candidate.request_id === 'string') {
      meta = {
        request_id: candidate.request_id,
        server_time:
          typeof candidate.server_time === 'string'
            ? candidate.server_time
            : meta.server_time,
      };
    }
  }

  return http_status === undefined ? meta : { ...meta, http_status };
}

function isApiResponse<T>(payload: unknown): payload is ApiResponse<T> {
  return (
    !!payload &&
    typeof payload === 'object' &&
    'ok' in payload &&
    typeof (payload as { ok: unknown }).ok === 'boolean'
  );
}

/** 交接约定中的异步任务信封：{request_id, processing_status, data, warnings, error}。 */
function isWireEnvelope(payload: unknown): payload is {
  request_id: string;
  processing_status: string;
  data?: unknown;
  warnings?: unknown;
  error?: unknown;
  server_time?: unknown;
} {
  return (
    !!payload &&
    typeof payload === 'object' &&
    typeof (payload as { request_id?: unknown }).request_id === 'string' &&
    typeof (payload as { processing_status?: unknown }).processing_status === 'string'
  );
}

function stringArray(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
}

function normalizeWireEnvelope<T>(
  payload: unknown,
  fallbackRequestId: string,
  http_status?: number,
): ApiResponse<T> | null {
  if (!isWireEnvelope(payload)) return null;
  const meta = metaOf(fallbackRequestId, payload, http_status);
  const warnings = stringArray(payload.warnings);
  const rawError = payload.error as
    | { code?: unknown; message?: unknown; details?: unknown; retryable?: unknown }
    | null
    | undefined;

  if (payload.processing_status === 'failed' || rawError) {
    return {
      ok: false,
      error: {
        code: typeof rawError?.code === 'string' ? rawError.code : 'INTERNAL',
        message:
          typeof rawError?.message === 'string'
            ? rawError.message
            : '后端处理失败，请稍后重试。',
        details:
          rawError?.details && typeof rawError.details === 'object'
            ? (rawError.details as Record<string, unknown>)
            : null,
        retryable: typeof rawError?.retryable === 'boolean' ? rawError.retryable : false,
      },
      meta,
      warnings,
    };
  }

  if (payload.data === null || payload.data === undefined) {
    return {
      ok: false,
      error: {
        code: 'INTERNAL',
        message: '后端仍在处理该请求，请稍后重试。',
        details: null,
        retryable: true,
      },
      meta,
      warnings,
    };
  }

  return { ok: true, data: payload.data as T, meta, warnings };
}

function statusToCode(status: number): ApiErrorCode {
  if (status === 401) return 'UNAUTHORIZED';
  if (status === 403) return 'FORBIDDEN';
  if (status === 404) return 'NOT_FOUND';
  if (status === 413) return 'FILE_TOO_LARGE';
  if (status === 415) return 'UNSUPPORTED_TYPE';
  if (status === 429) return 'RATE_LIMITED';
  return 'INTERNAL';
}

function defaultMessage(code: ApiErrorCode, status?: number): string {
  const copy = getErrorCopy(code);
  if (copy) return copy.message;
  return status ? `请求失败（HTTP ${status}），请稍后重试。` : '请求失败，请稍后重试。';
}

function failure(
  code: ApiErrorCode,
  message: string,
  retryable: boolean,
  request_id: string,
  server_time = new Date().toISOString(),
  warnings?: string[],
  details?: Record<string, unknown> | null,
  http_status?: number,
): ApiResponse<never> {
  const meta: ApiMeta = { request_id, server_time };
  if (http_status !== undefined) meta.http_status = http_status;
  return {
    ok: false,
    error: { code, message, retryable, details: details ?? null },
    meta,
    warnings,
  };
}

/**
 * 统一请求入口。所有远端调用必须经过 src/services 再走到这里，组件禁止直接 fetch。
 * Backend 约定返回 ApiResponse envelope；若返回裸数据，这里自动包装成功响应。
 * 调用方主动取消（组件卸载）会继续抛出 AbortError；超时与网络错误统一转成 ApiResponse。
 */
export async function apiFetch<T>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<ApiResponse<T>> {
  const request_id = createRequestId();
  const timeoutMs = options.timeoutMs ?? API_TIMEOUTS.default;
  const controller = new AbortController();
  let timedOut = false;

  const timer = window.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  const abortFromCaller = () => controller.abort();
  const callerSignal = options.signal;
  if (callerSignal) {
    if (callerSignal.aborted) controller.abort();
    else callerSignal.addEventListener('abort', abortFromCaller, { once: true });
  }

  try {
    const headers = new Headers(options.headers);
    headers.set('Accept', 'application/json');
    headers.set('X-Request-Id', request_id);
    if (activeBoxId) headers.set('X-Box-Id', activeBoxId);
    for (const [key, value] of Object.entries(authHeaders())) {
      headers.set(key, value);
    }

    let body: BodyInit | undefined;
    if (options.body !== undefined) {
      if (options.body instanceof FormData) {
        body = options.body;
      } else {
        headers.set('Content-Type', 'application/json');
        body = JSON.stringify(options.body);
      }
    }

    const response = await fetch(buildUrl(path, options.query), {
      method: options.method ?? 'GET',
      headers,
      body,
      signal: controller.signal,
    });

    if (
      response.status === 401 &&
      import.meta.env.VITE_AUTH_MODE === 'bearer'
    ) {
      // Access code changed or was revoked: drop the stale token once and let
      // AccessGate ask for the new one.
      try {
        window.localStorage.removeItem(AUTH_TOKEN_KEY);
      } catch {
        // Ignore storage failures; the page still shows the 401 error.
      }
      if (!window.location.pathname.startsWith('/__auth__')) {
        window.location.reload();
      }
    }

    const text = await response.text();
    let payload: unknown;
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch {
        if (response.ok) {
          return failure(
            'INTERNAL',
            '服务端返回的内容不是合法 JSON，请稍后重试或联系后端。',
            true,
            request_id,
          );
        }
        payload = text;
      }
    }

    if (!response.ok) {
      const wire = normalizeWireEnvelope<T>(payload, request_id, response.status);
      if (wire) return wire;
      if (isApiResponse<T>(payload) && payload.ok === false) {
        return {
          ok: false,
          error: payload.error,
          meta: metaOf(request_id, payload, response.status),
          warnings: payload.warnings,
        };
      }
      const code = statusToCode(response.status);
      const embedded = payload as
        | {
            error?: {
              code?: string;
              message?: string;
              retryable?: boolean;
              details?: Record<string, unknown> | null;
            };
          }
        | undefined;
      const finalCode = embedded?.error?.code ?? code;
      return failure(
        finalCode,
        embedded?.error?.message ?? defaultMessage(finalCode, response.status),
        embedded?.error?.retryable ??
          (response.status >= 500 || response.status === 429),
        request_id,
        metaOf(request_id, payload).server_time,
        undefined,
        embedded?.error?.details ?? null,
        response.status,
      );
    }

    const wire = normalizeWireEnvelope<T>(payload, request_id);
    if (wire) return wire;

    if (isApiResponse<T>(payload)) {
      return {
        ...payload,
        meta: metaOf(request_id, payload),
        warnings: payload.warnings ?? stringArray((payload as { warnings?: unknown }).warnings),
      };
    }

    return {
      ok: true,
      data: payload as T,
      meta: metaOf(request_id, payload),
    };
  } catch (error) {
    if (callerSignal?.aborted && !timedOut) {
      throw error;
    }
    if (timedOut) {
      return failure(
        'INTERNAL',
        `请求超过 ${Math.round(timeoutMs / 1000)} 秒未返回，可能是网络不稳定，请重试。`,
        true,
        request_id,
      );
    }
    return failure(
      'INTERNAL',
      '网络连接失败，请检查网络或后端服务后重试。',
      true,
      request_id,
    );
  } finally {
    window.clearTimeout(timer);
    callerSignal?.removeEventListener('abort', abortFromCaller);
  }
}
