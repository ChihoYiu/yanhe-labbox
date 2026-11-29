import type { Paper } from '@/contracts/domain';

export interface EvidenceTarget {
  paper_id: string;
  page_start: number | null;
  page_end?: number | null;
  paragraph_index: number | null;
  quote: string;
}

export type EvidenceLocation =
  | {
      kind: 'paragraph';
      page_number: number;
      paragraph_index: number;
      pid: string;
      page_range: [number, number];
    }
  | { kind: 'page'; page_number: number; page_range: [number, number] }
  | { kind: 'paper'; page_range: [number, number] | null }
  | { kind: 'unavailable'; reason: 'no_pages' | 'not_found' | 'fetch_failed' };

function normalize(text: string): string {
  return text
    .replace(/\u00AD/g, '')
    .replace(/\s+/g, ' ')
    .trim()
    .toLowerCase();
}

function pageRange(target: EvidenceTarget): [number, number] | null {
  if (target.page_start === null) return null;
  const end = target.page_end ?? target.page_start;
  return [
    Math.min(target.page_start, end),
    Math.max(target.page_start, end),
  ];
}

export function resolveEvidenceLocation(
  paper: Paper,
  target: EvidenceTarget,
): EvidenceLocation {
  if (paper.pages.length === 0) {
    return { kind: 'unavailable', reason: 'no_pages' };
  }

  const range = pageRange(target);
  const quote = normalize(target.quote);

  const inRange = (pageNumber: number) =>
    !range || (pageNumber >= range[0] && pageNumber <= range[1]);

  function matches(paragraph: string): boolean {
    if (!quote) return false;
    const text = normalize(paragraph);
    if (!text) return false;
    return text.includes(quote) || (text.length >= 20 && quote.includes(text));
  }

  // 1) page_start + paragraph_index 精确候选，必须通过引用文本校验，避免跨页误锚。
  if (target.page_start !== null && target.paragraph_index !== null) {
    const page = paper.pages.find((item) => item.page_number === target.page_start);
    const paragraph = page?.paragraphs[target.paragraph_index];
    if (paragraph !== undefined && (quote ? matches(paragraph) : true)) {
      return {
        kind: 'paragraph',
        page_number: target.page_start,
        paragraph_index: target.paragraph_index,
        pid: `${target.page_start}-${target.paragraph_index}`,
        page_range: range ?? [target.page_start, target.page_start],
      };
    }
  }

  // 2) 在 page_start..page_end 内按引用文本搜索；3) 全篇搜索。
  const searchScopes = range
    ? [
        paper.pages.filter((page) => inRange(page.page_number)),
        paper.pages,
      ]
    : [paper.pages];

  for (const pages of searchScopes) {
    for (const page of pages) {
      const index = page.paragraphs.findIndex((paragraph) => matches(paragraph));
      if (index >= 0) {
        return {
          kind: 'paragraph',
          page_number: page.page_number,
          paragraph_index: index,
          pid: `${page.page_number}-${index}`,
          page_range: range ?? [page.page_number, page.page_number],
        };
      }
    }
  }

  // 4) 回退到 page_start 页级锚点。
  if (target.page_start !== null) {
    const exists = paper.pages.some((page) => page.page_number === target.page_start);
    if (exists) {
      return {
        kind: 'page',
        page_number: target.page_start,
        page_range: range ?? [target.page_start, target.page_start],
      };
    }
  }

  // 5) 回退到论文顶部；引用原文由 UI 浮层展示。
  return { kind: 'paper', page_range: range };
}
