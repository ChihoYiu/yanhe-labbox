import { apiFetch } from '@/lib/api';
import type { Note } from '@/contracts/domain';
import type { NotesService } from '@/services/types';

export const httpNotesService: NotesService = {
  list: (box_id, options) =>
    apiFetch<Note[]>(`/boxes/${encodeURIComponent(box_id)}/notes`, {
      signal: options?.signal,
    }),
  create: (box_id, input) =>
    apiFetch<Note>(`/boxes/${encodeURIComponent(box_id)}/notes`, {
      method: 'POST',
      body: input,
    }),
  update: (note_id, input) =>
    apiFetch<Note>(`/notes/${encodeURIComponent(note_id)}`, {
      method: 'PATCH',
      body: input,
    }),
  remove: (note_id) =>
    apiFetch<null>(`/notes/${encodeURIComponent(note_id)}`, {
      method: 'DELETE',
    }),
};
