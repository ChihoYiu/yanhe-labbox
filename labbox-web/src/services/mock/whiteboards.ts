import type { WhiteboardService } from '@/services/types';
import { loadBoard, saveBoard } from '@/lib/whiteboard';
import { mockCall } from './request';

export const mockWhiteboardService: WhiteboardService = {
  get: (box_id, options) =>
    mockCall(() => {
      const board = loadBoard(box_id);
      return {
        schema_version: '1.0',
        box_id,
        version: 1,
        nodes: board.nodes,
        edges: board.edges,
        updated_at: null,
      };
    }, options),
  save: (box_id, { nodes, edges }) =>
    mockCall(() => {
      saveBoard(box_id, nodes, edges);
      return {
        schema_version: '1.0',
        box_id,
        version: 1,
        nodes,
        edges,
        updated_at: new Date().toISOString(),
      };
    }),
};
