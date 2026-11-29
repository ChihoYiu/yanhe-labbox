import { apiFetch } from '@/lib/api';
import type { WhiteboardBoard, WhiteboardService } from '@/services/types';

const path = (box_id: string) => `/boxes/${encodeURIComponent(box_id)}/whiteboard`;

export const httpWhiteboardService: WhiteboardService = {
  get: (box_id, options) =>
    apiFetch<WhiteboardBoard>(path(box_id), { signal: options?.signal }),
  save: (box_id, input) =>
    apiFetch<WhiteboardBoard>(path(box_id), {
      method: 'PUT',
      body: input,
    }),
};
