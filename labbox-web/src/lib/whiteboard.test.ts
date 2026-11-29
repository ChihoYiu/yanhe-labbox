import { beforeEach, describe, expect, it } from 'vitest';
import {
  DIRECTIONS,
  loadBoard,
  makePaperNode,
  makePaperNodeFromPaper,
  makeRelationEdge,
  removeNodeEdges,
  saveBoard,
} from './whiteboard';

beforeEach(() => {
  window.localStorage.clear();
});

describe('makePaperNode', () => {
  it('把表单字段映射成卡片数据，并按索引排成三列网格', () => {
    const node = makePaperNode(
      {
        title: 'Attention is all you need',
        author: 'Vaswani',
        year: 2017,
        summary: 'Transformer',
        direction: DIRECTIONS[1],
      },
      4,
    );

    expect(node.type).toBe('paper');
    expect(node.data.label).toBe('Attention is all you need');
    expect(node.data.year).toBe(2017);
    expect(node.data.color).toBe('var(--spectrum-2)');
    expect(node.position).toEqual({ x: 40 + 280, y: 40 + 170 });
  });
});

describe('makeRelationEdge', () => {
  it('创建带关系标签的有向边', () => {
    const edge = makeRelationEdge('paper-a', 'paper-b', '对比', []);
    expect(edge).not.toBeNull();
    expect(edge?.label).toBe('对比');
    expect(edge?.source).toBe('paper-a');
    expect(edge?.target).toBe('paper-b');
    expect(edge?.sourceHandle).toBe('source');
    expect(edge?.targetHandle).toBe('target');
  });

  it('拒绝自连和同一对节点的重复连线', () => {
    expect(makeRelationEdge('paper-a', 'paper-a', '引用', [])).toBeNull();
    const first = makeRelationEdge('paper-a', 'paper-b', '引用', []);
    expect(first).not.toBeNull();
    expect(makeRelationEdge('paper-a', 'paper-b', '对比', [first!])).toBeNull();
  });
});

describe('makePaperNodeFromPaper', () => {
  it('把盒内论文映射成带 paper_id 的节点', () => {
    const node = makePaperNodeFromPaper(
      {
        id: 'paper-1',
        schema_version: '1.0',
        box_id: 'box-1',
        title: 'Paper title',
        authors: ['A', 'B'],
        year: 2024,
        abstract: 'Abstract',
        language: 'en',
        source_type: 'pdf_upload',
        source_url: null,
        doi: null,
        file_name: 'paper.pdf',
        file_size_bytes: 1,
        file_ref: 'f1',
        processing_status: 'completed',
        warnings: [],
        error: null,
        pages: [],
        created_at: '',
        updated_at: '',
      },
      2,
    );
    expect(node.data.paper_id).toBe('paper-1');
    expect(node.data.author).toBe('A、B');
    expect(node.data.year).toBe(2024);
  });
});

describe('removeNodeEdges', () => {
  it('删除节点时一并清掉挂在它上面的连线', () => {
    const edges = [
      makeRelationEdge('a', 'b', '引用', [])!,
      makeRelationEdge('b', 'c', '改进', [])!,
      makeRelationEdge('c', 'd', '关联', [])!,
    ];
    const left = removeNodeEdges(edges, ['b']);
    expect(left.map((edge) => edge.id)).toEqual([edges[2].id]);
  });
});

describe('loadBoard / saveBoard', () => {
  it('按盒子隔离存储并往返保真', () => {
    const node = makePaperNode(
      { title: 'T', author: 'A', year: 2021, summary: 'S', direction: DIRECTIONS[3] },
      0,
    );
    const second = makePaperNode(
      { title: 'U', author: '', year: 2022, summary: '', direction: DIRECTIONS[0] },
      1,
    );
    const edge = makeRelationEdge(node.id, second.id, '改进', [])!;
    saveBoard('box-a', [node, second], [edge]);

    const loaded = loadBoard('box-a');
    expect(loaded.nodes).toHaveLength(2);
    expect(loaded.nodes[0].data.title).toBe('T');
    expect(loaded.nodes[0].data.color).toBe('var(--spectrum-4)');
    expect(loaded.edges[0].label).toBe('改进');
    expect(loadBoard('box-b').nodes).toHaveLength(0);
  });

  it('坏数据或悬空连线直接丢弃，不抛错', () => {
    window.localStorage.setItem('labbox.whiteboard.box-x.v1', '{"nodes":[{"id":1}],');
    expect(loadBoard('box-x')).toEqual({ nodes: [], edges: [] });

    window.localStorage.setItem(
      'labbox.whiteboard.box-y.v1',
      JSON.stringify({
        nodes: [{ id: 'a', position: { x: 0, y: 0 }, data: { label: 'A' } }],
        edges: [
          { id: 'e1', source: 'a', target: 'missing', label: '引用' },
          { id: 'e2', source: 'a', target: 'a', label: '引用' },
        ],
      }),
    );
    const loaded = loadBoard('box-y');
    expect(loaded.nodes).toHaveLength(1);
    expect(loaded.edges).toHaveLength(0);
  });
});