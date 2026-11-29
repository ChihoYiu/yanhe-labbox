import type { TranslationSegment } from '@/contracts/domain';

export interface ReaderParagraph {
  pid: string;
  page_number: number;
  paragraph_index: number;
  text: string;
}

export interface ReaderPage {
  page_number: number;
  paragraphs: ReaderParagraph[];
}

export type ReaderView = 'original' | 'translation' | 'parallel' | 'pdf';

export const FONT_SIZES = [
  { label: '小', size: 14 },
  { label: '中', size: 16 },
  { label: '大', size: 18 },
] as const;

export const READER_LINE_HEIGHT = 1.75;

export function paragraphPid(page_number: number, paragraph_index: number): string {
  return `${page_number}-${paragraph_index}`;
}

export function buildReaderPages(
  pages: Array<{ page_number: number; paragraphs: string[] }>,
): ReaderPage[] {
  return pages.map((page) => ({
    page_number: page.page_number,
    paragraphs: page.paragraphs.map((text, index) => ({
      pid: paragraphPid(page.page_number, index),
      page_number: page.page_number,
      paragraph_index: index,
      text,
    })),
  }));
}

export function flattenReaderPages(pages: ReaderPage[]): ReaderParagraph[] {
  return pages.flatMap((page) => page.paragraphs);
}

export function buildTranslationMap(
  segments: TranslationSegment[] | undefined,
): Map<string, TranslationSegment> {
  const map = new Map<string, TranslationSegment>();
  for (const segment of segments ?? []) {
    map.set(paragraphPid(segment.page_number, segment.paragraph_index), segment);
  }
  return map;
}
