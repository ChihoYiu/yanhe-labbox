/**
 * 前后端统一返回契约（遵循 docs/DATA-CONTRACT.md）。
 * 错误码为开放集合：已知码保留枚举提示，未知码按后端 message 展示。
 */

import type { ErrorInfo } from './domain';

export type KnownApiErrorCode =
  | 'UNAUTHORIZED'
  | 'FORBIDDEN'
  | 'NOT_FOUND'
  | 'PARSE_FAILED'
  | 'FILE_TOO_LARGE'
  | 'UNSUPPORTED_TYPE'
  | 'LLM_API_KEY_REQUIRED'
  | 'LLM_TIMEOUT'
  | 'INSUFFICIENT_EVIDENCE'
  | 'INCOMPATIBLE_DATA'
  | 'RATE_LIMITED'
  | 'INTERNAL'
  | 'CSV_ENCODING_UNSUPPORTED'
  | 'CSV_LIMIT_EXCEEDED'
  | 'INVALID_CSV';

export type ApiErrorCode = KnownApiErrorCode | (string & {});

export interface ApiMeta {
  request_id: string;
  server_time: string;
  /** 仅 HTTP 错误响应携带，用于区分 5xx 与网络错误的重试次数。 */
  http_status?: number;
}

/** 与领域层共享的 ErrorInfo（DATA-CONTRACT §10）。 */
export type ApiErrorBody = ErrorInfo;

export interface ApiSuccess<T> {
  ok: true;
  data: T;
  meta: ApiMeta;
  warnings?: string[];
}

export interface ApiFailure {
  ok: false;
  error: ApiErrorBody;
  meta: ApiMeta;
  warnings?: string[];
}

export type ApiResponse<T> = ApiSuccess<T> | ApiFailure;
