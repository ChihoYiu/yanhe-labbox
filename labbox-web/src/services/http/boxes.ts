import { apiFetch } from '@/lib/api';
import type { Box } from '@/contracts/domain';
import type { BoxService } from '@/services/types';

export const httpBoxService: BoxService = {
  listBoxes: (options) => apiFetch<Box[]>('/boxes', { signal: options?.signal }),
  getBox: (box_id, options) =>
    apiFetch<Box>(`/boxes/${encodeURIComponent(box_id)}`, { signal: options?.signal }),
  createBox: (input) =>
    apiFetch<Box>('/boxes', {
      method: 'POST',
      body: input,
    }),
  removeBox: (box_id) =>
    apiFetch<{ papers: number; datasets: number; analyses: number; notes: number; qa: number }>(
      `/boxes/${encodeURIComponent(box_id)}`,
      { method: 'DELETE', query: { confirm: 'true' } },
    ),
};
