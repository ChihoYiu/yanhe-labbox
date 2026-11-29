import { ApiCallError, isAbortError } from './errors';
import { getErrorCopy } from './copy/error-codes';

export interface ApiErrorCopy {
  title: string;
  reason: string;
  hint: string;
}

const FALLBACK_HINT = '请重试；如果持续失败，请把错误码和请求 ID 发给成员 B。';

export function getApiErrorCopy(error: unknown): ApiErrorCopy {
  if (error instanceof ApiCallError) {
    const copy = getErrorCopy(error.code);
    if (copy) {
      return { title: copy.title, reason: copy.message, hint: copy.hint };
    }
    return {
      title: '请求失败',
      reason: error.message,
      hint: FALLBACK_HINT,
    };
  }
  if (isAbortError(error)) {
    return {
      title: '请求已取消',
      reason: '页面切换或请求被主动取消。',
      hint: '如果仍需要这份内容，请重试。',
    };
  }
  return {
    title: '加载失败',
    reason:
      error instanceof Error && error.message
        ? error.message
        : '网络请求没有完成。',
    hint: '请检查网络后重试；如果持续失败，请联系成员 B。',
  };
}