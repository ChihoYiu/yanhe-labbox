import { describe, expect, it } from 'vitest';
import { ApiCallError } from '@/lib/errors';
import { getApiErrorCopy } from '@/lib/api-error-copy';
import {
  ERROR_CODE_COPY,
  getErrorCopy,
  getErrorHint,
  getErrorMessage,
  getErrorTitle,
  isKnownErrorCode,
} from './error-codes';

const REQUIRED_CODES = [
  'UNAUTHORIZED',
  'FORBIDDEN',
  'NOT_FOUND',
  'PARSE_FAILED',
  'PAPER_PARSE_FAILED',
  'PAPER_PARTIAL_TEXT',
  'INSUFFICIENT_EVIDENCE',
  'INCOMPATIBLE_DATA',
  'MAPPING_NOT_CONFIRMED',
  'LLM_TIMEOUT',
  'RATE_LIMITED',
  'INTERNAL',
  'FILE_TOO_LARGE',
  'UNSUPPORTED_TYPE',
  'CSV_LIMIT_EXCEEDED',
  'INVALID_CSV',
  'CSV_TOO_LARGE',
  'CSV_TOO_MANY_ROWS',
  'CSV_TOO_MANY_COLUMNS',
  'CSV_NO_HEADER',
  'CSV_ENCODING_UNSUPPORTED',
  'CSV_MIXED_TYPES',
  'ANALYSIS_FAILED',
  'COMPARABILITY_UNKNOWN',
  'CHART_DATA_EXPIRED',
  'FIT_INSUFFICIENT_SAMPLES',
] as const;

const meta = { request_id: 'test', server_time: '2026-11-21T00:00:00.000Z' };

describe('ERROR_CODE_COPY', () => {
  it.each(REQUIRED_CODES)('%s 有完整的标题、文案与建议', (code) => {
    expect(isKnownErrorCode(code)).toBe(true);
    const copy = getErrorCopy(code);
    expect(copy?.title.trim()).not.toBe('');
    expect(copy?.message.trim()).not.toBe('');
    expect(copy?.hint.trim()).not.toBe('');
  });

  it('每个条目都包含三段文案', () => {
    for (const [code, copy] of Object.entries(ERROR_CODE_COPY)) {
      expect(copy.title, code).toBeTruthy();
      expect(copy.message, code).toBeTruthy();
      expect(copy.hint, code).toBeTruthy();
    }
  });

  it('已知 code 分别返回集中文案与建议', () => {
    expect(getErrorTitle('ANALYSIS_FAILED')).toBe('分析未能完成');
    expect(getErrorMessage('ANALYSIS_FAILED')).toContain('没有生成可用结果');
    expect(getErrorHint('ANALYSIS_FAILED')).toContain('检查映射');
    expect(getErrorMessage('CSV_NO_HEADER')).toBe('未检测到表头行');
    expect(getErrorMessage('MAPPING_NOT_CONFIRMED')).toContain('确认映射');
  });

  it('未知 code 返回 null 标记，不伪造文案', () => {
    expect(isKnownErrorCode('SOMETHING_NEW')).toBe(false);
    expect(getErrorCopy('SOMETHING_NEW')).toBeNull();
  });

  it('未知 code 回退到调用方提供的 error.message', () => {
    expect(getErrorMessage('SOMETHING_NEW', '后端新错误')).toBe('后端新错误');
    expect(getErrorHint('SOMETHING_NEW', '自定义下一步')).toBe('自定义下一步');
    expect(getErrorMessage(null, '空错误码')).toBe('空错误码');
  });
});

describe('getApiErrorCopy 使用集中表', () => {
  it('已知 code 覆盖后端 message，使用统一文案', () => {
    const error = new ApiCallError(
      { code: 'CSV_MIXED_TYPES', message: 'backend message', retryable: false },
      meta,
    );
    const copy = getApiErrorCopy(error);
    expect(copy.title).toBe('CSV 列类型不一致');
    expect(copy.reason).toBe('某些列包含混合类型，请检查原始数据');
    expect(copy.hint).toContain('统一该列的数据类型');
  });

  it('未知 code 回退到后端 message', () => {
    const error = new ApiCallError(
      { code: 'SOMETHING_NEW', message: '后端新错误', retryable: false },
      meta,
    );
    const copy = getApiErrorCopy(error);
    expect(copy.title).toBe('请求失败');
    expect(copy.reason).toBe('后端新错误');
  });

  it('普通异常保留自身 message', () => {
    const copy = getApiErrorCopy(new Error('网络中断'));
    expect(copy.title).toBe('加载失败');
    expect(copy.reason).toBe('网络中断');
  });
});