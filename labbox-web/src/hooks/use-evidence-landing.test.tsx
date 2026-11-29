import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import type { Evidence } from '@/contracts/domain';
import type { EvidenceLandingState } from '@/hooks/use-evidence-jump';
import { useEvidenceLanding } from './use-evidence-landing';

const span: Evidence = {
  id: 'ev-1',
  schema_version: '1.0',
  box_id: 'box-1',
  paper_id: 'paper-1',
  section: null,
  page_start: 2,
  page_end: 2,
  paragraph_index: 0,
  text: '引用原文',
  translated_text: null,
  language: 'en',
  created_at: '2026-11-20T00:00:00.000Z',
};

function Demo() {
  const { panel } = useEvidenceLanding(true);
  return (
    <div>
      <div data-paper-top />
      <div data-page="1">页一</div>
      <div data-paragraph-id="2-0">目标段落</div>
      {panel ? (
        <p data-testid="panel">
          {panel.hint}:{panel.quote}
        </p>
      ) : null}
    </div>
  );
}

function renderWithLanding(landing: EvidenceLandingState) {
  return render(
    <MemoryRouter
      initialEntries={[
        { pathname: '/box/box-1/paper/paper-1', state: landing },
      ]}
    >
      <Demo />
    </MemoryRouter>,
  );
}

describe('useEvidenceLanding', () => {
  it('段落命中 → PulseHighlight 一次', async () => {
    renderWithLanding({
      evidence: {
        span,
        location: {
          kind: 'paragraph',
          page_number: 2,
          paragraph_index: 0,
          pid: '2-0',
          page_range: [2, 2],
        },
        quote: '引用原文',
        hint: null,
        nonce: 1,
      },
    });

    const target = document.querySelector('[data-paragraph-id="2-0"]');
    await waitFor(() =>
      expect(target?.classList.contains('animate-pulse-highlight')).toBe(true),
    );
  });

  it('跨页 → 页级锚点并展示 crossPage 面板', async () => {
    renderWithLanding({
      evidence: {
        span,
        location: { kind: 'page', page_number: 1, page_range: [1, 3] },
        quote: '完整的跨页引用原文',
        hint: 'crossPage',
        nonce: 2,
      },
    });

    const panel = await screen.findByTestId('panel');
    expect(panel.textContent).toBe('crossPage:完整的跨页引用原文');
    const page = document.querySelector('[data-page="1"]');
    await waitFor(() =>
      expect(page?.classList.contains('animate-pulse-highlight')).toBe(true),
    );
  });
});
