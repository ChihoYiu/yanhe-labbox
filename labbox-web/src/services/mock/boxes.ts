import type { BoxService } from '@/services/types';
import { db } from './state';
import { mockCall, mockFail, nextId } from './request';

export const mockBoxService: BoxService = {
  listBoxes: (options) => mockCall(() => db.boxes, options),

  getBox: (box_id, options) =>
    mockCall(() => {
      const box = db.boxes.find((item) => item.id === box_id);
      if (!box) return mockFail('NOT_FOUND', '未找到该课题盒子，可能已被删除。');
      return box;
    }, options),

  createBox: ({ name, description }) =>
    mockCall(() => {
      const trimmed = name.trim();
      if (!trimmed) {
        return mockFail('INTERNAL', '盒子名称不能为空。');
      }
      const now = new Date().toISOString();
      const box = {
        id: nextId('box'),
        schema_version: '1.0',
        name: trimmed,
        description: description.trim() || null,
        created_at: now,
        updated_at: now,
        paper_ids: [],
        dataset_ids: [],
        analysis_ids: [],
      };
      db.boxes.push(box);
      return box;
    }),
  removeBox: (box_id) =>
    mockCall(() => {
      const before = {
        papers: db.papers.filter((item) => item.box_id === box_id).length,
        datasets: db.datasets.filter((item) => item.box_id === box_id).length,
        analyses: db.analyses.filter((item) => item.box_id === box_id).length,
        qa: db.messages.filter((item) => item.box_id === box_id).length,
      };
      db.boxes = db.boxes.filter((item) => item.id !== box_id);
      db.papers = db.papers.filter((item) => item.box_id !== box_id);
      db.datasets = db.datasets.filter((item) => item.box_id !== box_id);
      db.analyses = db.analyses.filter((item) => item.box_id !== box_id);
      db.messages = db.messages.filter((item) => item.box_id !== box_id);
      db.evidence = db.evidence.filter((item) => item.box_id !== box_id);
      return { ...before, notes: 0 };
    }),
};
