import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { EmptyState, type EmptyStateVariant } from './empty-state';

describe('EmptyState', () => {
  it('渲染标题、说明与操作', () => {
    render(
      <EmptyState
        title="还没有论文"
        description="先导入一篇论文。"
        action={<button type="button">导入论文</button>}
      />,
    );
    expect(screen.getByText('还没有论文')).toBeTruthy();
    expect(screen.getByText('先导入一篇论文。')).toBeTruthy();
    expect(screen.getByRole('button', { name: '导入论文' })).toBeTruthy();
  });

  it('inline 使用水平排布，page 使用大留白', () => {
    const cases: Array<[EmptyStateVariant, string]> = [
      ['page', 'py-16'],
      ['section', 'py-10'],
      ['inline', 'flex-row'],
    ];
    for (const [variant, marker] of cases) {
      const { container, unmount } = render(
        <EmptyState variant={variant} title="空" />,
      );
      expect((container.firstElementChild as HTMLElement).className).toContain(marker);
      unmount();
    }
  });
});