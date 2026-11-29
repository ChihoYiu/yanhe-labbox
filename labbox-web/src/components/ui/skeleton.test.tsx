import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { Skeleton, type SkeletonVariant } from './skeleton';

const VARIANTS: SkeletonVariant[] = [
  'card',
  'table-row',
  'paragraph',
  'message',
  'chart',
  'stat-block',
];

describe('Skeleton', () => {
  it('不带 variant 时保持单条骨架', () => {
    const { container } = render(<Skeleton className="h-4 w-10" />);
    const root = container.firstElementChild as HTMLElement;
    expect(root.getAttribute('aria-hidden')).toBe('true');
    expect(root.className).toContain('skeleton');
  });

  it('所有 variant 都渲染内容形状且对读屏隐藏', () => {
    for (const variant of VARIANTS) {
      const { container, unmount } = render(<Skeleton variant={variant} />);
      const root = container.firstElementChild as HTMLElement;
      expect(root.getAttribute('aria-hidden')).toBe('true');
      expect(root.querySelectorAll('.skeleton').length).toBeGreaterThan(0);
      unmount();
    }
  });
});