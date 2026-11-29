import type { Paper, PaperPage, TranslationSegment } from '@/contracts/domain';
import type { PaperLinkMetadata, PaperService } from '@/services/types';
import {
  db,
  schedulePaper,
  settlePapers,
} from './state';
import { mockCall, mockFail, nextId } from './request';

function findPaper(paper_id: string): Paper | undefined {
  settlePapers();
  return db.papers.find((paper) => paper.id === paper_id);
}

function isHttpUrl(value: string): boolean {
  try {
    const url = new URL(value);
    return url.protocol === 'http:' || url.protocol === 'https:';
  } catch {
    return false;
  }
}

function hostSourceType(value: string): 'doi' | 'url' {
  try {
    const host = new URL(value).hostname.toLowerCase();
    return host === 'doi.org' || host.endsWith('.doi.org') ? 'doi' : 'url';
  } catch {
    return 'url';
  }
}

function insertPaper(
  box_id: string,
  fields: Partial<Paper>,
  pages: PaperPage[],
  settleDelayMs: number,
): Paper {
  const now = new Date().toISOString();
  const paper: Paper = {
    id: nextId('paper'),
    schema_version: '1.0',
    box_id,
    title: null,
    authors: [],
    year: null,
    abstract: null,
    language: null,
    source_type: 'pdf_upload',
    source_url: null,
    doi: null,
    file_name: null,
    file_size_bytes: null,
    file_ref: null,
    processing_status: 'queued',
    warnings: [],
    error: null,
    pages: [],
    created_at: now,
    updated_at: now,
    ...fields,
  };
  db.papers.push(paper);
  const box = db.boxes.find((item) => item.id === box_id);
  if (box) {
    box.paper_ids.push(paper.id);
    box.updated_at = now;
  }
  if (
    paper.processing_status === 'processing' ||
    paper.processing_status === 'queued'
  ) {
    schedulePaper(
      paper.id,
      { processing_status: 'completed', error: null, pages, updated_at: new Date().toISOString() },
      settleDelayMs,
    );
  } else {
    paper.pages = pages;
  }
  return paper;
}

export const mockPaperService: PaperService = {
  listPapers: (box_id, options) =>
    mockCall(() => {
      settlePapers();
      return db.papers.filter((paper) => paper.box_id === box_id);
    }, options),

  getPaper: (paper_id, options) =>
    mockCall(() => {
      const paper = findPaper(paper_id);
      if (!paper) return mockFail('NOT_FOUND', '未找到该论文，可能已被移除。');
      return paper;
    }, options),

  listTranslations: (paper_id, page_number, options) =>
    mockCall(() => {
      const exists = findPaper(paper_id);
      if (!exists) return mockFail('NOT_FOUND', '未找到该论文，无法读取译文。');
      return db.translations.filter(
        (segment) =>
          segment.paper_id === paper_id &&
          (page_number === undefined || segment.page_number === page_number),
      );
    }, options),

  translatePaper: (paper_id) =>
    mockCall(() => {
      const paper = findPaper(paper_id);
      if (!paper) return mockFail('NOT_FOUND', '未找到该论文，无法翻译。');
      if (paper.processing_status === 'failed') {
        return mockFail('PARSE_FAILED', '论文解析失败，缺少正文，暂时无法翻译。');
      }
      if (paper.processing_status !== 'completed') {
        return mockFail('INTERNAL', '论文仍在解析中，请稍后再试。', true);
      }
      return db.translations.filter((segment) => segment.paper_id === paper_id);
    }),

  translateSegment: (paper_id, page_number, paragraph_index) =>
    mockCall(() => {
      const paper = findPaper(paper_id);
      if (!paper) return mockFail('NOT_FOUND', '未找到该论文，无法翻译。');
      if (paper.processing_status === 'failed') {
        return mockFail('PARSE_FAILED', '论文解析失败，缺少正文，暂时无法翻译。');
      }
      if (paper.processing_status !== 'completed') {
        return mockFail('INTERNAL', '论文仍在解析中，请稍后再试。', true);
      }
      const page = paper.pages.find((item) => item.page_number === page_number);
      const original_text = page?.paragraphs[paragraph_index];
      if (original_text === undefined) {
        return mockFail('NOT_FOUND', '这一段正文不存在，可能已重新解析。');
      }

      const existing = db.translations.find(
        (segment) =>
          segment.paper_id === paper_id &&
          segment.page_number === page_number &&
          segment.paragraph_index === paragraph_index,
      );
      if (existing) return existing;

      const segment: TranslationSegment = {
        id: nextId('tr'),
        paper_id,
        page_number,
        paragraph_index,
        original_text,
        // 演示用：没有预置译文的段落返回带标记的占位译文，不做假成功。
        translated_text: `（Mock 机器翻译）${original_text}`,
        status: 'translated',
      };
      db.translations.push(segment);
      return segment;
    }),

  getPdfSource: (paper_id, options) =>
    mockCall(() => {
      const paper = findPaper(paper_id);
      if (!paper) return mockFail('NOT_FOUND', '未找到该论文。');
      const demoPdfs: Record<string, string> = {
        'paper-additive': '/mock-pdfs/paper-additive.pdf',
        'paper-moisture': '/mock-pdfs/paper-moisture.pdf',
      };
      const url = demoPdfs[paper.id] ?? null;
      return { url, page_count: url ? paper.pages.length : null };
    }, options),

  getExperimentInfo: (paper_id, options) =>
    mockCall(() => {
      const paper = findPaper(paper_id);
      if (!paper) return mockFail('NOT_FOUND', '未找到该论文。');
      const info = db.experiments.find((item) => item.paper_id === paper_id);
      if (!info) {
        return mockFail(
          'NOT_FOUND',
          paper.processing_status === 'failed'
            ? '论文解析失败，尚未提取实验信息。'
            : '该论文还没有结构化的实验信息。',
        );
      }
      return info;
    }, options),

  listExperimentInfos: (_box_id, paper_id, options) =>
    mockCall(() => {
      const items = db.experiments.filter((item) => item.paper_id === paper_id);
      if (items.length === 0) return mockFail('NOT_FOUND', '该论文还没有结构化的实验信息。');
      return items;
    }, options),
  reextractBoxExperiments: (_box_id) =>
    mockCall(() => ({ experiments: db.experiments.length })),

  listEvidence: (box_id, options) =>
    mockCall(() => db.evidence.filter((item) => item.box_id === box_id), options),

  getEvidenceSpan: (evidence_id, options) =>
    mockCall(() => {
      const span = db.evidence.find((item) => item.id === evidence_id);
      if (!span) return mockFail('NOT_FOUND', '来源片段已移除。');
      return span;
    }, options),

  createFromFile: (box_id, { file_id, file_name }) =>
    mockCall(() => {
      if (!db.boxes.some((item) => item.id === box_id)) {
        return mockFail('NOT_FOUND', '未找到该课题盒子。');
      }
      if (!file_id.trim()) {
        return mockFail('INTERNAL', '缺少上传文件标识，请重新上传。');
      }
      const baseName = file_name.replace(/\.[^.]+$/, '').trim();
      if (!baseName) return mockFail('INTERNAL', '文件名不能为空。');

      return insertPaper(
        box_id,
        {
          title: baseName,
          authors: [],
          year: new Date().getFullYear(),
          abstract: null,
          source_url: null,
          source_type: 'pdf_upload',
          file_name,
          processing_status: 'processing',
          error: null,
        },
        [
          {
            page_number: 1,
            paragraphs: [
              `（Mock 解析）已接收上传文件「${file_name}」，正文由解析服务按页与段落重建。`,
              '真实环境由成员 B 的上传与解析服务提取 PDF 文本层；这里用于演示上传进度与解析状态流转。',
            ],
          },
        ],
        2_600,
      );
    }),

  createFromText: (box_id, { title, text, source_url }) =>
    mockCall(() => {
      if (!db.boxes.some((item) => item.id === box_id)) {
        return mockFail('NOT_FOUND', '未找到该课题盒子。');
      }
      const trimmedTitle = title.trim();
      const body = text.trim();
      if (!trimmedTitle) return mockFail('INTERNAL', '论文标题不能为空。');
      if (!body) return mockFail('INTERNAL', '粘贴的正文不能为空。');
      const trimmedSource = source_url?.trim() ?? '';
      if (trimmedSource && !isHttpUrl(trimmedSource)) {
        return mockFail('INTERNAL', '来源链接需要以 http:// 或 https:// 开头。');
      }

      const paragraphs = body
        .split(/\n{2,}/)
        .map((paragraph) => paragraph.trim())
        .filter(Boolean);

      return insertPaper(
        box_id,
        {
          title: trimmedTitle,
          authors: ['（粘贴正文导入）'],
          year: new Date().getFullYear(),
          abstract: body.slice(0, 160),
          source_url: trimmedSource || null,
          source_type: 'pasted_text',
          processing_status: 'processing',
          error: null,
        },
        [{ page_number: 1, paragraphs }],
        2_200,
      );
    }),

  resolveLink: ({ url }) =>
    mockCall<PaperLinkMetadata>(() => {
      const trimmed = url.trim();
      if (!isHttpUrl(trimmed)) {
        return mockFail(
          'INTERNAL',
          '链接格式不正确，请填写以 http:// 或 https:// 开头的完整地址。',
        );
      }

      const host = new URL(trimmed).hostname.toLowerCase();
      if (host === 'arxiv.org' || host.endsWith('.arxiv.org')) {
        return {
          title: 'Damp-heat stability of FA/Cs perovskite solar cells: an arXiv record',
          authors: ['Lin, Y.', 'Zhao, M.', 'Chen, R.'],
          year: 2024,
          source_url: trimmed,
        };
      }
      if (
        host === 'doi.org' ||
        host === 'www.nature.com' ||
        host === 'nature.com' ||
        host === 'www.sciencedirect.com' ||
        host === 'link.springer.com'
      ) {
        return {
          title: 'Additive engineering for damp-heat stable perovskite photovoltaics',
          authors: ['Wang, L.', 'Fischer, D.'],
          year: 2023,
          source_url: trimmed,
        };
      }
      return mockFail(
        'NOT_FOUND',
        '没有从该链接识别到题录信息，请手动填写标题与作者。',
      );
    }),

  createFromLink: (box_id, { url, title, authors, year }) =>
    mockCall(() => {
      if (!db.boxes.some((item) => item.id === box_id)) {
        return mockFail('NOT_FOUND', '未找到该课题盒子。');
      }
      const trimmedUrl = url.trim();
      if (!isHttpUrl(trimmedUrl)) {
        return mockFail('INTERNAL', '来源链接需要以 http:// 或 https:// 开头。');
      }
      const trimmedTitle = title.trim();
      if (!trimmedTitle) return mockFail('INTERNAL', '论文标题不能为空。');
      if (!Number.isInteger(year)) {
        return mockFail('INTERNAL', '年份需要是整数。');
      }
      return insertPaper(
        box_id,
        {
          title: trimmedTitle,
          authors: authors.map((author) => author.trim()).filter(Boolean),
          year,
          abstract: null,
          source_url: trimmedUrl,
          source_type: hostSourceType(trimmedUrl),
          processing_status: 'completed',
          error: null,
        },
        [],
        0,
      );
    }),

  reparsePaper: (paper_id) =>
    mockCall(() => {
      const paper = findPaper(paper_id);
      if (!paper) return mockFail('NOT_FOUND', '未找到该论文。');
      if (paper.processing_status !== 'failed') {
        return mockFail('INTERNAL', '只有解析失败的论文需要重新解析。');
      }

      paper.processing_status = 'processing';
      paper.error = null;
      schedulePaper(
        paper.id,
        {
          processing_status: 'completed',
          error: null,
          pages: [
            {
              page_number: 1,
              paragraphs: [
                `[OCR 重建] ${paper.abstract ?? '（无摘要）'}`,
                '（Mock）扫描件经 OCR 重建后恢复正文；真实环境由成员 B 的解析任务完成。',
              ],
            },
          ],
          updated_at: new Date().toISOString(),
        },
        2_500,
      );
      return paper;
    }),

  renamePaper: (paper_id, { title }) =>
    mockCall(() => {
      const paper = findPaper(paper_id);
      if (!paper) return mockFail('NOT_FOUND', '未找到该论文，可能已被移除。');
      const trimmed = title.trim();
      if (!trimmed) return mockFail('INTERNAL', '论文标题不能为空。');
      paper.title = trimmed;
      const box = db.boxes.find((item) => item.id === paper.box_id);
      if (box) box.updated_at = new Date().toISOString();
      return paper;
    }),

  removePaper: (paper_id) =>
    mockCall(() => {
      const index = db.papers.findIndex((item) => item.id === paper_id);
      if (index < 0) return mockFail('NOT_FOUND', '未找到该论文，可能已被移除。');
      const [paper] = db.papers.splice(index, 1);

      const box = db.boxes.find((item) => item.id === paper.box_id);
      if (box) {
        box.paper_ids = box.paper_ids.filter((id) => id !== paper_id);
        box.updated_at = new Date().toISOString();
      }
      db.translations = db.translations.filter((item) => item.paper_id !== paper_id);
      db.evidence = db.evidence.filter((item) => item.paper_id !== paper_id);
      db.experiments = db.experiments.filter((item) => item.paper_id !== paper_id);
      db.mappings = db.mappings.filter((item) => item.paper_id !== paper_id);
      db.messages = db.messages.map((message) => ({
        ...message,
        citations: message.citations.filter((item) => item.paper_id !== paper_id),
      }));
      return null;
    }),
};
