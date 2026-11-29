import type { ReactNode } from 'react';
import { act, renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Evidence, Paper } from '@/contracts/domain';
import { services } from '@/services';
import { toast } from '@/components/ui/toast';
import { useEvidenceJump } from './use-evidence-jump';

vi.mock('@/services', () => ({
  services: {
    papers: {
      getEvidenceSpan: vi.fn(),
      getPaper: vi.fn(),
    },
  },
}));

vi.mock('@/components/ui/toast', () => ({ toast: vi.fn() }));

const meta = { request_id: 'test', server_time: '2026-11-20T00:00:00.000Z' };

function paper(pages: Paper['pages']): Paper {
  return {
    id: 'paper-1',
    schema_version: '1.0',
    box_id: 'box-1',
    title: '测试论文',
    authors: [],
    year: 2024,
    abstract: null,
    language: 'en',
    source_type: 'pdf_upload',
    source_url: null,
    doi: null,
    file_name: null,
    file_size_bytes: null,
    file_ref: null,
    processing_status: 'completed',
    warnings: [],
    error: null,
    pages,
    created_at: '2026-11-20T00:00:00.000Z',
    updated_at: '2026-11-20T00:00:00.000Z',
  };
}

function span(overrides: Partial<Evidence> = {}): Evidence {
  return {
    id: 'ev-1',
    schema_version: '1.0',
    box_id: 'box-1',
    paper_id: 'paper-1',
    section: 'Results',
    page_start: 2,
    page_end: 2,
    paragraph_index: 0,
    text: 'The PEAI additive improved T80 at 85 C.',
    translated_text: 'PEAI 添加剂提升了 T80。',
    language: 'en',
    created_at: '2026-11-20T00:00:00.000Z',
    ...overrides,
  };
}

const failure = (code: string, message: string) => ({
  ok: false as const,
  error: { code, message, retryable: false },
  meta,
});

interface Sink {
  pathname: string;
  state: unknown;
}

function LocationProbe({ sink }: { sink: Sink }) {
  const location = useLocation();
  sink.pathname = location.pathname;
  sink.state = location.state;
  return null;
}

function setup() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const sink: Sink = { pathname: '/box/box-1', state: null };
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={['/box/box-1']}>
        {children}
        <LocationProbe sink={sink} />
      </MemoryRouter>
    </QueryClientProvider>
  );
  const { result } = renderHook(() => useEvidenceJump({ evidence_id: 'ev-1' }), {
    wrapper,
  });
  return { result, sink, queryClient };
}

function landingOf(sink: Sink) {
  return (sink.state as {
    evidence: {
      location: { kind: string; pid?: string; page_number?: number };
      hint: string | null;
    };
  }).evidence;
}

describe('useEvidenceJump', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('EvidenceSpan 404 → toast 来源片段已移除，不导航', async () => {
    vi.mocked(services.papers.getEvidenceSpan).mockResolvedValue(
      failure('NOT_FOUND', '来源片段已移除。'),
    );
    const { result, sink } = setup();
    await waitFor(() => expect(result.current.error?.code).toBe('NOT_FOUND'));

    await act(async () => {
      result.current.jump();
      await Promise.resolve();
    });

    await waitFor(() =>
      expect(toast).toHaveBeenCalledWith('error', '来源片段已移除'),
    );
    expect(sink.pathname).toBe('/box/box-1');
  });

  it('论文不存在 → toast 来源论文已不在当前盒子，不导航', async () => {
    vi.mocked(services.papers.getEvidenceSpan).mockResolvedValue({
      ok: true,
      data: span(),
      meta,
    });
    vi.mocked(services.papers.getPaper).mockResolvedValue(
      failure('NOT_FOUND', '论文不存在'),
    );
    const { result, sink } = setup();
    await waitFor(() => expect(result.current.span).toBeDefined());

    await act(async () => {
      result.current.jump();
      await Promise.resolve();
    });

    await waitFor(() =>
      expect(toast).toHaveBeenCalledWith('error', '来源论文已不在当前盒子'),
    );
    expect(sink.pathname).toBe('/box/box-1');
  });

  it('无 page_start 与 paragraph_index → 论文顶部 + cannotLocate 提示', async () => {
    vi.mocked(services.papers.getEvidenceSpan).mockResolvedValue({
      ok: true,
      data: span({ page_start: null, page_end: null, paragraph_index: null }),
      meta,
    });
    vi.mocked(services.papers.getPaper).mockResolvedValue({
      ok: true,
      data: paper([{ page_number: 1, paragraphs: ['第一页。'] }]),
      meta,
    });
    const { result, sink } = setup();
    await waitFor(() => expect(result.current.span).toBeDefined());

    await act(async () => {
      result.current.jump();
      await Promise.resolve();
    });

    await waitFor(() => expect(sink.pathname).toBe('/box/box-1/paper/paper-1'));
    const landing = landingOf(sink);
    expect(landing.location.kind).toBe('paper');
    expect(landing.hint).toBe('cannotLocate');
  });

  it('page_start + paragraph_index → 段落锚点', async () => {
    vi.mocked(services.papers.getEvidenceSpan).mockResolvedValue({
      ok: true,
      data: span(),
      meta,
    });
    vi.mocked(services.papers.getPaper).mockResolvedValue({
      ok: true,
      data: paper([
        { page_number: 1, paragraphs: ['第一页。'] },
        { page_number: 2, paragraphs: ['The PEAI additive improved T80 at 85 C.'] },
      ]),
      meta,
    });
    const { result, sink } = setup();
    await waitFor(() => expect(result.current.span).toBeDefined());

    await act(async () => {
      result.current.jump();
      await Promise.resolve();
    });

    await waitFor(() => expect(landingOf(sink).location.kind).toBe('paragraph'));
    expect(landingOf(sink).location.pid).toBe('2-0');
    expect(landingOf(sink).hint).toBeNull();
  });

  it('只有 page_start → 页级锚点', async () => {
    vi.mocked(services.papers.getEvidenceSpan).mockResolvedValue({
      ok: true,
      data: span({ paragraph_index: null, text: '不存在的引用' }),
      meta,
    });
    vi.mocked(services.papers.getPaper).mockResolvedValue({
      ok: true,
      data: paper([
        { page_number: 1, paragraphs: ['第一页。'] },
        { page_number: 2, paragraphs: ['第二页。'] },
      ]),
      meta,
    });
    const { result, sink } = setup();
    await waitFor(() => expect(result.current.span).toBeDefined());

    await act(async () => {
      result.current.jump();
      await Promise.resolve();
    });

    await waitFor(() => expect(landingOf(sink).location.kind).toBe('page'));
    expect(landingOf(sink).location.page_number).toBe(2);
  });

  it('跨页 → 跳 page_start 页顶 + crossPage 提示', async () => {
    vi.mocked(services.papers.getEvidenceSpan).mockResolvedValue({
      ok: true,
      data: span({ page_start: 1, page_end: 3, paragraph_index: 0 }),
      meta,
    });
    vi.mocked(services.papers.getPaper).mockResolvedValue({
      ok: true,
      data: paper([
        { page_number: 1, paragraphs: ['The PEAI additive improved T80 at 85 C.'] },
        { page_number: 2, paragraphs: ['第二页。'] },
        { page_number: 3, paragraphs: ['第三页。'] },
      ]),
      meta,
    });
    const { result, sink } = setup();
    await waitFor(() => expect(result.current.span).toBeDefined());

    await act(async () => {
      result.current.jump();
      await Promise.resolve();
    });

    await waitFor(() => expect(landingOf(sink).location.kind).toBe('page'));
    expect(landingOf(sink).location.page_number).toBe(1);
    expect(landingOf(sink).hint).toBe('crossPage');
  });

  it('同一 evidence_id 连点两次只请求一次 span', async () => {
    vi.mocked(services.papers.getEvidenceSpan).mockResolvedValue({
      ok: true,
      data: span(),
      meta,
    });
    vi.mocked(services.papers.getPaper).mockResolvedValue({
      ok: true,
      data: paper([{ page_number: 2, paragraphs: ['The PEAI additive improved T80 at 85 C.'] }]),
      meta,
    });
    const { result } = setup();
    await waitFor(() => expect(result.current.span).toBeDefined());

    await act(async () => {
      result.current.jump();
      result.current.jump();
      await Promise.resolve();
    });

    await waitFor(() =>
      expect(services.papers.getEvidenceSpan).toHaveBeenCalledTimes(1),
    );
  });
});
