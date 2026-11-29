import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiCallError } from './errors';
import { reportError } from './sentry';
import { createQueryClient, shouldRetryQuery } from './query-client';

vi.mock('./sentry', () => ({ reportError: vi.fn() }));

function apiError({
  retryable = true,
  http_status,
  code = 'INTERNAL',
}: {
  retryable?: boolean;
  http_status?: number;
  code?: string;
} = {}) {
  return new ApiCallError(
    { code, message: '失败', details: null, retryable },
    {
      request_id: 'req-1',
      server_time: '2026-11-21T00:00:00.000Z',
      http_status,
    },
  );
}

describe('shouldRetryQuery', () => {
  it('中止请求不重试', () => {
    const abort = new DOMException('aborted', 'AbortError');
    expect(shouldRetryQuery(0, abort)).toBe(false);
  });

  it('不可重试的 ApiCallError 不重试', () => {
    expect(shouldRetryQuery(0, apiError({ retryable: false, http_status: 500 }))).toBe(
      false,
    );
  });

  it('网络错误（无 http_status）最多重试 2 次', () => {
    const error = apiError();
    expect(shouldRetryQuery(0, error)).toBe(true);
    expect(shouldRetryQuery(1, error)).toBe(true);
    expect(shouldRetryQuery(2, error)).toBe(false);
  });

  it('5xx 只额外重试 1 次', () => {
    const error = apiError({ http_status: 503 });
    expect(shouldRetryQuery(0, error)).toBe(true);
    expect(shouldRetryQuery(1, error)).toBe(false);
  });

  it('429 按网络错误处理，最多重试 2 次', () => {
    const error = apiError({ http_status: 429 });
    expect(shouldRetryQuery(1, error)).toBe(true);
    expect(shouldRetryQuery(2, error)).toBe(false);
  });

  it('非接口错误按通用上限重试', () => {
    expect(shouldRetryQuery(1, new Error('boom'))).toBe(true);
    expect(shouldRetryQuery(2, new Error('boom'))).toBe(false);
  });
});

describe('createQueryClient', () => {
  beforeEach(() => {
    vi.mocked(reportError).mockClear();
  });

  it('应用统一 staleTime 与重试策略', () => {
    const client = createQueryClient();
    const options = client.getDefaultOptions();
    expect(options.queries?.staleTime).toBe(30_000);
    expect(options.queries?.refetchOnWindowFocus).toBe(false);
    expect(options.queries?.retry).toBe(shouldRetryQuery);
    expect(options.mutations?.retry).toBe(false);
  });

  it('查询失败上报到 Sentry', async () => {
    const client = createQueryClient();
    const error = new Error('boom');
    await expect(
      client.fetchQuery({
        queryKey: ['boxes'],
        queryFn: () => Promise.reject(error),
        retry: false,
      }),
    ).rejects.toThrow('boom');
    expect(reportError).toHaveBeenCalledWith(
      error,
      expect.objectContaining({ kind: 'query', query_key: ['boxes'] }),
    );
  });

  it('中止错误不上报', async () => {
    const client = createQueryClient();
    const abort = new DOMException('aborted', 'AbortError');
    await expect(
      client.fetchQuery({
        queryKey: ['papers'],
        queryFn: () => Promise.reject(abort),
        retry: false,
      }),
    ).rejects.toBe(abort);
    expect(reportError).not.toHaveBeenCalled();
  });
});