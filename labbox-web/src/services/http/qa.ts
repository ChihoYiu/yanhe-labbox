import { apiFetch, API_TIMEOUTS } from '@/lib/api';
import type { QaMessage } from '@/contracts/domain';
import type { QaService } from '@/services/types';
import { llmRequestHeaders } from '@/lib/llm-settings';

export const httpQaService: QaService = {
  listMessages: (box_id, options) =>
    apiFetch<QaMessage[]>(`/boxes/${encodeURIComponent(box_id)}/qa/messages`, {
      signal: options?.signal,
    }),
  ask: (box_id, input) =>
    apiFetch<QaMessage>(`/boxes/${encodeURIComponent(box_id)}/qa`, {
      method: 'POST',
      body: input,
      headers: llmRequestHeaders(),
      timeoutMs: API_TIMEOUTS.qa,
    }),
  clearMessages: (box_id) =>
    apiFetch<{ removed: number }>(`/boxes/${encodeURIComponent(box_id)}/qa/messages`, {
      method: 'DELETE',
      query: { confirm: 'true' },
    }),
};
