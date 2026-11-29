import { describe, expect, it } from 'vitest';
import type { ErrorInfo, QARecord } from '@/contracts/domain';
import {
  initialQaState,
  qaReducer,
  selectQaView,
  type QaStreamState,
} from './qa-reducer';
import { QA_COPY } from './qa-copy';

function record(overrides: Partial<QARecord> = {}): QARecord {
  return {
    id: 'qa-1',
    schema_version: '1.0',
    box_id: 'box-1',
    question: 'T80 是多少？',
    answer: null,
    answer_type: 'experiment_extraction',
    citations: [],
    processing_status: 'processing',
    error: null,
    warnings: [],
    created_at: '2026-11-20T00:00:00.000Z',
    completed_at: null,
    ...overrides,
  };
}

const failedError: ErrorInfo = {
  code: 'LLM_TIMEOUT',
  message: '模型超时',
  details: null,
  retryable: true,
};

describe('qaReducer', () => {
  it('start → queued', () => {
    const state = qaReducer(initialQaState, { type: 'start' });
    expect(state.status).toBe('queued');
    expect(state.streamText).toBe('');
  });

  it('record → processing，token 累加', () => {
    let state = qaReducer(initialQaState, { type: 'start' });
    state = qaReducer(state, { type: 'record', record: record() });
    state = qaReducer(state, { type: 'token', text: '逐' });
    state = qaReducer(state, { type: 'token', text: '字' });
    expect(state.status).toBe('processing');
    expect(state.streamText).toBe('逐字');
  });

  it('done → completed 并丢弃 buffer', () => {
    let state: QaStreamState = qaReducer(initialQaState, {
      type: 'record',
      record: record(),
    });
    state = qaReducer(state, { type: 'token', text: '半截' });
    state = qaReducer(state, {
      type: 'done',
      record: record({ processing_status: 'completed', answer: '最终回答' }),
    });
    expect(state.status).toBe('completed');
    expect(state.streamText).toBe('');
    expect(state.record?.answer).toBe('最终回答');
    expect(state.error).toBeNull();
  });

  it('done → partial 保留 warnings，不写 error', () => {
    const state = qaReducer(initialQaState, {
      type: 'done',
      record: record({
        processing_status: 'partial',
        warnings: ['第 3 篇未解析'],
      }),
    });
    expect(state.status).toBe('partial');
    expect(state.record?.warnings).toEqual(['第 3 篇未解析']);
    expect(state.error).toBeNull();
  });

  it('error → failed，只带 ErrorInfo', () => {
    const state = qaReducer(
      qaReducer(initialQaState, { type: 'start' }),
      { type: 'error', error: failedError },
    );
    expect(state.status).toBe('failed');
    expect(state.error?.code).toBe('LLM_TIMEOUT');
  });
});

describe('selectQaView', () => {
  it('五态 badge/aria 映射', () => {
    const statuses = ['queued', 'processing', 'completed', 'partial', 'failed'] as const;
    const tones = {
      queued: 'neutral',
      processing: 'pending',
      completed: 'success',
      partial: 'warn',
      failed: 'error',
    } as const;
    for (const status of statuses) {
      const view = selectQaView({
        status,
        record: record({ processing_status: status }),
        error: status === 'failed' ? failedError : null,
      });
      expect(view.status).toBe(status);
      expect(view.badge.tone).toBe(tones[status]);
    }
  });

  it('failed 显示重试与 assertive', () => {
    const view = selectQaView({
      status: 'failed',
      record: record({ processing_status: 'failed', error: failedError }),
      error: failedError,
    });
    expect(view.showRetry).toBe(true);
    expect(view.ariaLive).toBe('assertive');
  });

  it('partial 无 warnings → 兜底文案', () => {
    const view = selectQaView({
      status: 'partial',
      record: record({ processing_status: 'partial', warnings: [] }),
      error: null,
    });
    expect(view.showWarnings).toBe(true);
    expect(view.warnings).toEqual([QA_COPY.partialFallback]);
  });

  it('partial 有 warnings → 原样展示', () => {
    const view = selectQaView({
      status: 'partial',
      record: record({ processing_status: 'partial', warnings: ['缺少第三篇'] }),
      error: null,
    });
    expect(view.warnings).toEqual(['缺少第三篇']);
  });
});
