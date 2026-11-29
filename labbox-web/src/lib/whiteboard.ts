import { MarkerType, type Edge, type Node } from '@xyflow/react';
import type { Paper } from '@/contracts/domain';

export const DIRECTIONS = [
  { label: '机理研究', tone: 1 },
  { label: '材料设计', tone: 2 },
  { label: '工艺优化', tone: 3 },
  { label: '表征方法', tone: 4 },
  { label: '其他方向', tone: 5 },
] as const;

export type Direction = (typeof DIRECTIONS)[number];

export const RELATIONS = ['引用', '改进', '对比', '关联'] as const;
export type Relation = (typeof RELATIONS)[number];

export interface PaperData extends Record<string, unknown> {
  label: string;
  title: string;
  author: string;
  year: number;
  summary: string;
  direction: string;
  tone: number;
  color: string;
  /** 来源盒内论文 id；手动录入的卡片为 null。 */
  paper_id?: string | null;
}

export type PaperNode = Node<PaperData, 'paper'>;

export interface PaperInput {
  title: string;
  author: string;
  year: number;
  summary: string;
  direction: Direction;
  paper_id?: string | null;
}

export interface BoardSnapshot {
  nodes: PaperNode[];
  edges: Edge[];
}

const STORAGE_PREFIX = 'labbox.whiteboard';
const STORAGE_VERSION = 1;

function storageKey(boxId: string): string {
  return `${STORAGE_PREFIX}.${boxId}.v1`;
}

export function colorForTone(tone: number): string {
  return `var(--spectrum-${Math.min(5, Math.max(1, Math.round(tone)))})`;
}

export function makePaperNode(input: PaperInput, index: number): PaperNode {
  const tone = input.direction.tone;
  const id = `paper-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
  return {
    id,
    type: 'paper',
    position: {
      x: 40 + (index % 3) * 280,
      y: 40 + Math.floor(index / 3) * 170,
    },
    data: {
      label: input.title,
      title: input.title,
      author: input.author,
      year: input.year,
      summary: input.summary,
      direction: input.direction.label,
      tone,
      color: colorForTone(tone),
      paper_id: input.paper_id ?? null,
    },
  };
}

/** Build a board card from a box paper, preserving its id for duplicate checks. */
export function makePaperNodeFromPaper(paper: Paper, index: number): PaperNode {
  return makePaperNode(
    {
      title: paper.title || paper.file_name || '未命名论文',
      author: paper.authors.join('、'),
      year: paper.year ?? 0,
      summary: paper.abstract ?? '',
      direction: DIRECTIONS[0],
      paper_id: paper.id,
    },
    index,
  );
}

export function makeRelationEdge(
  source: string,
  target: string,
  label: Relation,
  existing: Edge[],
  handles?: { sourceHandle?: string | null; targetHandle?: string | null },
): Edge | null {
  if (source === target) return null;
  if (existing.some((edge) => edge.source === source && edge.target === target)) return null;
  return {
    id: `edge-${source}-${target}-${Date.now().toString(36)}`,
    source,
    target,
    sourceHandle: handles?.sourceHandle ?? 'source',
    targetHandle: handles?.targetHandle ?? 'target',
    label,
    type: 'routed',
    markerEnd: {
      type: MarkerType.ArrowClosed,
      width: 16,
      height: 16,
      color: 'var(--ink-muted, #64748b)',
    },
    style: { stroke: 'var(--ink-muted, #64748b)', strokeWidth: 1.5 },
    labelStyle: { fill: 'var(--ink-secondary, #475569)', fontSize: 11 },
    labelBgStyle: { fill: 'var(--surface, #ffffff)' },
    labelBgPadding: [6, 3],
    labelBgBorderRadius: 4,
  };
}

export function removeNodeEdges(edges: Edge[], removedIds: string[]): Edge[] {
  if (removedIds.length === 0) return edges;
  return edges.filter(
    (edge) => !removedIds.includes(edge.source) && !removedIds.includes(edge.target),
  );
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function parseNode(raw: unknown): PaperNode | null {
  if (!isRecord(raw) || typeof raw.id !== 'string' || !isRecord(raw.position)) return null;
  if (typeof raw.position.x !== 'number' || typeof raw.position.y !== 'number') return null;
  const data = isRecord(raw.data) ? raw.data : {};
  const tone = typeof data.tone === 'number' ? Math.min(5, Math.max(1, Math.round(data.tone))) : 1;
  const label = typeof data.label === 'string' ? data.label : '';
  return {
    id: raw.id,
    type: 'paper',
    position: { x: raw.position.x, y: raw.position.y },
    data: {
      label,
      title: typeof data.title === 'string' ? data.title : label,
      author: typeof data.author === 'string' ? data.author : '',
      year: typeof data.year === 'number' ? data.year : 0,
      summary: typeof data.summary === 'string' ? data.summary : '',
      direction: typeof data.direction === 'string' ? data.direction : DIRECTIONS[0].label,
      tone,
      color: colorForTone(tone),
      paper_id: typeof data.paper_id === 'string' ? data.paper_id : null,
    },
  };
}

function parseEdge(raw: unknown): Edge | null {
  if (!isRecord(raw) || typeof raw.id !== 'string') return null;
  if (typeof raw.source !== 'string' || typeof raw.target !== 'string') return null;
  if (raw.source === raw.target) return null;
  const base = makeRelationEdge(raw.source, raw.target, '关联', []);
  if (!base) return null;
  return {
    ...base,
    id: raw.id,
    label: typeof raw.label === 'string' ? raw.label : '关联',
  };
}

export function loadBoard(boxId: string): BoardSnapshot {
  if (typeof window === 'undefined') return { nodes: [], edges: [] };
  try {
    const parsed: unknown = JSON.parse(window.localStorage.getItem(storageKey(boxId)) ?? 'null');
    if (!isRecord(parsed)) return { nodes: [], edges: [] };
    const nodes = Array.isArray(parsed.nodes)
      ? parsed.nodes.map(parseNode).filter((node): node is PaperNode => node !== null)
      : [];
    const known = new Set(nodes.map((node) => node.id));
    const edges = Array.isArray(parsed.edges)
      ? parsed.edges
          .map(parseEdge)
          .filter((edge): edge is Edge => edge !== null)
          .filter((edge) => known.has(edge.source) && known.has(edge.target))
      : [];
    return { nodes, edges };
  } catch {
    return { nodes: [], edges: [] };
  }
}

export function saveBoard(boxId: string, nodes: PaperNode[], edges: Edge[]): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(
      storageKey(boxId),
      JSON.stringify({
        version: STORAGE_VERSION,
        nodes: nodes.map(({ id, position, data }) => ({ id, position, data })),
        edges: edges.map(({ id, source, target, label }) => ({ id, source, target, label })),
      }),
    );
  } catch {
    // 存储被禁用（隐私模式/配额）时白板仍可用，只是不记忆。
  }
}