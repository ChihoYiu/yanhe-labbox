import { useCallback, useEffect, useMemo, useReducer, useRef } from 'react';
import type { AnswerSource, AnswerStreamRequest } from '@/services/types';
import {
  initialQaState,
  qaReducer,
  selectQaView,
} from '@/components/agent/qa-reducer';

export function useAnswerStream(source: AnswerSource | null) {
  const [state, dispatch] = useReducer(qaReducer, initialQaState);
  const abortRef = useRef<(() => void) | null>(null);

  const abort = useCallback(() => {
    abortRef.current?.();
    abortRef.current = null;
  }, []);

  const start = useCallback(
    (request: AnswerStreamRequest) => {
      abort();
      dispatch({ type: 'start' });
      if (!source) {
        dispatch({
          type: 'error',
          error: {
            code: 'INTERNAL',
            message: '缺少回答数据源。',
            details: null,
            retryable: true,
          },
        });
        return;
      }
      const handle = source.start(request, {
        onRecord: (record) => dispatch({ type: 'record', record }),
        onToken: (text) => dispatch({ type: 'token', text }),
        onDone: (record) => dispatch({ type: 'done', record }),
        onError: (error) => dispatch({ type: 'error', error }),
      });
      abortRef.current = handle.abort;
    },
    [abort, source],
  );

  const reset = useCallback(() => {
    abort();
    dispatch({ type: 'reset' });
  }, [abort]);

  useEffect(() => () => abortRef.current?.(), []);

  const view = useMemo(
    () => selectQaView({ status: state.status, record: state.record, error: state.error }),
    [state.status, state.record, state.error],
  );

  return { ...state, view, start, abort, reset };
}
