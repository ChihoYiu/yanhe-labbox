import type { ErrorInfo, ProcessingStatus, QARecord } from '@/contracts/domain';
import type { StatusKind } from '@/components/ui/status-badge';
import { QA_COPY } from './qa-copy';

export interface QaStreamState {
  status: ProcessingStatus | null;
  record: QARecord | null;
  streamText: string;
  error: ErrorInfo | null;
}

export const initialQaState: QaStreamState = {
  status: null,
  record: null,
  streamText: '',
  error: null,
};

export type QaAction =
  | { type: 'start' }
  | { type: 'record'; record: QARecord }
  | { type: 'token'; text: string }
  | { type: 'done'; record: QARecord }
  | { type: 'error'; error: ErrorInfo }
  | { type: 'reset' };

function fallbackError(): ErrorInfo {
  return {
    code: 'INTERNAL',
    message: QA_COPY.failedTitle,
    details: null,
    retryable: true,
  };
}

export function qaReducer(state: QaStreamState, action: QaAction): QaStreamState {
  switch (action.type) {
    case 'start':
      return { status: 'queued', record: null, streamText: '', error: null };
    case 'record': {
      const sameRecord = state.record?.id === action.record.id;
      return {
        status: action.record.processing_status,
        record: action.record,
        streamText: sameRecord ? state.streamText : '',
        error:
          action.record.processing_status === 'failed'
            ? (action.record.error ?? fallbackError())
            : null,
      };
    }
    case 'token':
      if (!action.text) return state;
      return { ...state, streamText: state.streamText + action.text };
    case 'done':
      return {
        status: action.record.processing_status,
        record: action.record,
        // 丢弃流式 buffer，最终文本只认 QARecord.answer。
        streamText: '',
        error:
          action.record.processing_status === 'failed'
            ? (action.record.error ?? fallbackError())
            : null,
      };
    case 'error':
      return {
        ...state,
        status: 'failed',
        error: action.error,
      };
    case 'reset':
      return initialQaState;
  }
}

export interface QaView {
  status: ProcessingStatus;
  badge: { label: string; tone: StatusKind };
  showRetry: boolean;
  showWarnings: boolean;
  warnings: string[];
  ariaLive: 'off' | 'polite' | 'assertive';
  error: ErrorInfo | null;
}

const BADGES: Record<ProcessingStatus, { label: string; tone: StatusKind }> = {
  queued: { label: '排队中', tone: 'neutral' },
  processing: { label: '生成中', tone: 'pending' },
  completed: { label: '已完成', tone: 'success' },
  partial: { label: '部分完成', tone: 'warn' },
  failed: { label: '失败', tone: 'error' },
};

function normalizeWarnings(value: string[] | undefined): string[] {
  return (value ?? []).map((item) => item.trim()).filter(Boolean);
}

export function selectQaView(input: {
  status: ProcessingStatus | null;
  record: QARecord | null;
  error: ErrorInfo | null;
}): QaView {
  const status: ProcessingStatus = input.error
    ? 'failed'
    : (input.status ?? input.record?.processing_status ?? 'queued');
  const error =
    status === 'failed'
      ? (input.error ?? input.record?.error ?? fallbackError())
      : null;

  if (status === 'partial') {
    const warnings = normalizeWarnings(input.record?.warnings);
    return {
      status,
      badge: BADGES.partial,
      showRetry: false,
      showWarnings: true,
      // 路径 A：真实 warnings；路径 B：唯一兜底文案（不出现空提示条）。
      warnings: warnings.length > 0 ? warnings : [QA_COPY.partialFallback],
      ariaLive: 'polite',
      error: null,
    };
  }

  return {
    status,
    badge: BADGES[status],
    showRetry: status === 'failed',
    showWarnings: false,
    warnings: [],
    ariaLive:
      status === 'failed' ? 'assertive' : status === 'processing' ? 'polite' : 'off',
    error,
  };
}
