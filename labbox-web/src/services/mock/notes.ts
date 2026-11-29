import type { Note } from '@/contracts/domain';
import type { NotesService } from '@/services/types';
import { mockCall, mockFail, nextId } from './request';

let notes: Note[] = [];

function now() {
  return new Date().toISOString();
}

export const mockNotesService: NotesService = {
  list: (box_id, options) =>
    mockCall(
      () =>
        notes
          .filter((note) => note.box_id === box_id)
          .sort((a, b) => a.created_at.localeCompare(b.created_at)),
      options,
    ),
  create: (box_id, input) =>
    mockCall(() => {
      const content = input.content.trim();
      if (!content) return mockFail('NOTE_CONTENT_REQUIRED', '笔记正文不能为空。');
      const note: Note = {
        id: nextId('note'),
        schema_version: '1.0',
        box_id,
        title: input.title?.trim() || null,
        content,
        source: input.source || 'manual',
        created_at: now(),
        updated_at: now(),
      };
      notes = [...notes, note];
      return note;
    }),
  update: (note_id, input) =>
    mockCall(() => {
      const found = notes.find((note) => note.id === note_id);
      if (!found) return mockFail('NOT_FOUND', '找不到这条笔记。');
      if (input.title !== undefined) found.title = input.title.trim() || null;
      if (input.content !== undefined) found.content = input.content.trim();
      if (!found.content) return mockFail('NOTE_CONTENT_REQUIRED', '笔记正文不能为空。');
      found.updated_at = now();
      return found;
    }),
  remove: (note_id) =>
    mockCall(() => {
      const before = notes.length;
      notes = notes.filter((note) => note.id !== note_id);
      if (notes.length === before) return mockFail('NOT_FOUND', '找不到这条笔记。');
      return null;
    }),
};
