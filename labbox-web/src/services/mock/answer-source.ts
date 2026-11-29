import type { ErrorInfo } from '@/contracts/domain';
import type {
  AnswerSource,
  AnswerStreamHandlers,
  AnswerStreamRequest,
} from '@/services/types';
import { mockQaService } from './qa';

export type MockAnswerMode =
  | 'auto'
  | 'completed'
  | 'partial'
  | 'failed'
  | 'queued'
  | 'processing';

export interface MockAnswerSourceOptions {
  /** 默认 auto：跟随 mock 服务状态；其余值用于手动切换五态演示。 */
  mode?: MockAnswerMode;
  charDelayMs?: number;
  pollIntervalMs?: number;
}

const MOCK_FAILURE: ErrorInfo = {
  code: 'INTERNAL',
  message: 'Mock 生成失败（演示）。真实失败由后端返回 ErrorInfo。',
  details: null,
  retryable: true,
};

export function createMockAnswerSource(
  options: MockAnswerSourceOptions = {},
): AnswerSource {
  const mode = options.mode ?? 'auto';
  const charDelayMs = options.charDelayMs ?? 20;
  const pollIntervalMs = options.pollIntervalMs ?? 250;

  return {
    start(request: AnswerStreamRequest, handlers: AnswerStreamHandlers) {
      const controller = new AbortController();

      const wait = (ms: number) =>
        new Promise<void>((resolve) => {
          const timer = window.setTimeout(resolve, ms);
          controller.signal.addEventListener(
            'abort',
            () => {
              window.clearTimeout(timer);
              resolve();
            },
            { once: true },
          );
        });

      void (async () => {
        try {
          if (mode === 'failed') {
            await wait(250);
            if (!controller.signal.aborted) handlers.onError(MOCK_FAILURE);
            return;
          }

          const created = await mockQaService.ask(request.box_id, {
            question: request.question,
            answer_type: request.answer_type,
          });
          if (controller.signal.aborted) return;
          if (!created.ok) {
            handlers.onError(created.error);
            return;
          }

          const initial = created.data;
          if (mode === 'queued' || mode === 'processing') {
            handlers.onRecord({ ...initial, processing_status: mode });
            return;
          }

          handlers.onRecord(initial);

          let final = initial;
          const deadline = Date.now() + 15_000;
          while (
            !controller.signal.aborted &&
            (final.processing_status === 'queued' ||
              final.processing_status === 'processing') &&
            Date.now() < deadline
          ) {
            await wait(pollIntervalMs);
            if (controller.signal.aborted) return;
            const history = await mockQaService.listMessages(request.box_id);
            if (history.ok) {
              final = history.data.find((item) => item.id === initial.id) ?? final;
            }
          }
          if (controller.signal.aborted) return;

          if (mode === 'completed') {
            final = { ...final, processing_status: 'completed', warnings: [], error: null };
          } else if (mode === 'partial') {
            final = {
              ...final,
              processing_status: 'partial',
              warnings:
                final.warnings && final.warnings.length > 0
                  ? final.warnings
                  : ['Mock 演示：部分资料未覆盖。'],
              error: null,
            };
          }

          const answer = final.answer ?? '';
          for (const char of Array.from(answer)) {
            if (controller.signal.aborted) return;
            handlers.onToken(char);
            if (charDelayMs > 0) await wait(charDelayMs);
          }
          if (controller.signal.aborted) return;
          handlers.onDone(final);
        } catch (cause) {
          if (controller.signal.aborted) return;
          handlers.onError({
            code: 'INTERNAL',
            message: cause instanceof Error ? cause.message : 'Mock 流式生成失败。',
            details: null,
            retryable: true,
          });
        }
      })();

      return { abort: () => controller.abort() };
    },
  };
}
