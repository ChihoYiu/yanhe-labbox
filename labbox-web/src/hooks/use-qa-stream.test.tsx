import { act, renderHook } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { QARecord } from '@/contracts/domain';
import type { AnswerSource, AnswerStreamHandlers } from '@/services/types';
import { useAnswerStream } from './use-qa-stream';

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

describe('useAnswerStream', () => {
  it('done 后丢弃流式 buffer，以 QARecord.answer 为准', () => {
    let handlers: AnswerStreamHandlers | undefined;
    const abort = vi.fn();
    const source: AnswerSource = {
      start: (_request, next) => {
        handlers = next;
        return { abort };
      },
    };

    const { result, unmount } = renderHook(() => useAnswerStream(source));

    act(() => result.current.start({ box_id: 'box-1', question: 'T80？' }));
    expect(result.current.status).toBe('queued');

    act(() => handlers!.onRecord(record()));
    expect(result.current.status).toBe('processing');

    act(() => handlers!.onToken('半截'));
    expect(result.current.streamText).toBe('半截');

    act(() =>
      handlers!.onDone(
        record({ processing_status: 'completed', answer: '最终回答' }),
      ),
    );
    expect(result.current.streamText).toBe('');
    expect(result.current.record?.answer).toBe('最终回答');
    expect(result.current.view.status).toBe('completed');

    unmount();
    expect(abort).toHaveBeenCalledTimes(1);
  });

  it('error 后进入 failed 视图', () => {
    let handlers: AnswerStreamHandlers | undefined;
    const source: AnswerSource = {
      start: (_request, next) => {
        handlers = next;
        return { abort: vi.fn() };
      },
    };
    const { result } = renderHook(() => useAnswerStream(source));

    act(() => result.current.start({ box_id: 'box-1', question: 'T80？' }));
    act(() =>
      handlers!.onError({
        code: 'LLM_TIMEOUT',
        message: '超时',
        details: null,
        retryable: true,
      }),
    );

    expect(result.current.status).toBe('failed');
    expect(result.current.view.showRetry).toBe(true);
    expect(result.current.view.error?.code).toBe('LLM_TIMEOUT');
  });
});
