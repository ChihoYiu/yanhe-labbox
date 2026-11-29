import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { ErrorInfo, Evidence, Paper } from '@/contracts/domain';
import { useEvidenceJump } from '@/hooks/use-evidence-jump';
import { EvidenceLink } from './evidence-link';

vi.mock('@/hooks/use-evidence-jump', () => ({ useEvidenceJump: vi.fn() }));

const paper: Paper = {
  id: 'paper-1',
  schema_version: '1.0',
  box_id: 'box-1',
  title: '添加剂工程与湿热稳定性',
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
  pages: [],
  created_at: '2026-11-20T00:00:00.000Z',
  updated_at: '2026-11-20T00:00:00.000Z',
};

const span: Evidence = {
  id: 'ev-1',
  schema_version: '1.0',
  box_id: 'box-1',
  paper_id: 'paper-1',
  section: 'Results',
  page_start: 2,
  page_end: 4,
  paragraph_index: 0,
  text: 'The PEAI additive improved T80 at 85 °C.',
  translated_text: 'PEAI 添加剂提升了 T80 寿命。',
  language: 'en',
  created_at: '2026-11-20T00:00:00.000Z',
};

const missingError: ErrorInfo = {
  code: 'NOT_FOUND',
  message: '来源片段已移除。',
  details: null,
  retryable: false,
};

function mockJump(overrides: Partial<ReturnType<typeof useEvidenceJump>> = {}) {
  const jump = vi.fn();
  vi.mocked(useEvidenceJump).mockReturnValue({
    jump,
    isLoading: false,
    error: null,
    span,
    paper,
    sourceMissing: false,
    ...overrides,
  });
  return jump;
}

describe('EvidenceLink', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('citation variant 渲染标题、页码范围与 quote', () => {
    mockJump();
    const { asFragment } = render(
      <EvidenceLink evidence_id="ev-1" variant="citation" />,
    );
    expect(screen.getByText('添加剂工程与湿热稳定性')).toBeTruthy();
    expect(screen.getByText('第 2–4 页')).toBeTruthy();
    expect(screen.getByText('The PEAI additive improved T80 at 85 °C.')).toBeTruthy();
    expect(asFragment()).toMatchSnapshot();
  });

  it('badge variant 渲染角标并带 aria-label', () => {
    mockJump();
    const { asFragment } = render(
      <EvidenceLink evidence_id="ev-1" variant="badge" label="2" />,
    );
    expect(screen.getByText('2')).toBeTruthy();
    expect(
      screen.getByRole('button', { name: '引用第 2 条，点击跳转原文' }),
    ).toBeTruthy();
    expect(asFragment()).toMatchSnapshot();
  });

  it('inline variant 渲染行内链接', () => {
    mockJump();
    const { asFragment } = render(
      <EvidenceLink evidence_id="ev-1" variant="inline" label="来源 1" />,
    );
    expect(screen.getByRole('button', { name: '跳转到论文第 2 页' })).toBeTruthy();
    expect(screen.getByText('来源 1')).toBeTruthy();
    expect(asFragment()).toMatchSnapshot();
  });

  it('hover 预览展示 EvidenceSpan 原文与译文', async () => {
    mockJump();
    render(<EvidenceLink evidence_id="ev-1" variant="citation" />);
    fireEvent.mouseEnter(screen.getByRole('button').parentElement!);

    const preview = await screen.findByRole('tooltip');
    expect(preview.textContent).toContain('添加剂工程与湿热稳定性');
    expect(preview.textContent).toContain('第 2–4 页');
    expect(preview.textContent).toContain('The PEAI additive improved T80');
    expect(preview.textContent).toContain('PEAI 添加剂提升了 T80 寿命。');
  });

  it('span 缺失时用 Citation fallback_quote，并提示来源已移除', async () => {
    mockJump({ span: undefined, error: missingError });
    render(
      <EvidenceLink
        evidence_id="ev-1"
        variant="citation"
        fallback_quote="来自 Citation 的引用原文"
      />,
    );
    fireEvent.mouseEnter(screen.getByRole('button').parentElement!);
    const preview = await screen.findByRole('tooltip');
    expect(preview.textContent).toContain('来自 Citation 的引用原文');
    expect(preview.textContent).toContain('来源已移除');
  });

  it('点击调用 jump，loading 时按钮禁用', () => {
    const jump = mockJump();
    const { rerender } = render(
      <EvidenceLink evidence_id="ev-1" variant="badge" label="1" />,
    );
    fireEvent.click(screen.getByRole('button'));
    expect(jump).toHaveBeenCalledTimes(1);

    mockJump({ isLoading: true });
    rerender(<EvidenceLink evidence_id="ev-1" variant="badge" label="1" />);
    expect((screen.getByRole('button') as HTMLButtonElement).disabled).toBe(true);
  });

  it('连续点击各自触发 jump（请求缓存由 useEvidenceJump 保证）', () => {
    const jump = mockJump();
    render(<EvidenceLink evidence_id="ev-1" variant="inline" label="来源" />);
    const button = screen.getByRole('button');
    fireEvent.click(button);
    fireEvent.click(button);
    expect(jump).toHaveBeenCalledTimes(2);
  });
});

describe('EvidencePreview fallback rendering', () => {
  beforeEach(() => vi.clearAllMocks());

  it('缺失来源但保留已知信息时仍显示 preview', async () => {
    mockJump({ span: undefined, paper: undefined, error: missingError });
    render(
      <EvidenceLink evidence_id="ev-1" variant="badge" fallback_quote="已知原文" />,
    );
    fireEvent.mouseEnter(screen.getByRole('button').parentElement!);
    await waitFor(() => expect(screen.getByRole('tooltip')).toBeTruthy());
  });
});
