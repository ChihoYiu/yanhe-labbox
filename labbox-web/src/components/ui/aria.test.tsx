import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { EmptyState } from './empty-state';
import { Skeleton } from './skeleton';
import { StatusBadge } from './status-badge';
import { Toast, toast } from './toast';

describe('aria baseline', () => {
  afterEach(() => {
    vi.clearAllTimers();
  });

  it('StatusBadge 暴露中文可访问名称', () => {
    render(<StatusBadge status="warn" />);
    expect(screen.getByLabelText('需注意')).toBeTruthy();
  });

  it('StatusBadge 优先使用调用方传入的文案', () => {
    render(<StatusBadge status="error">解析失败</StatusBadge>);
    expect(screen.getByLabelText('解析失败')).toBeTruthy();
  });

  it('Skeleton 同时标记 aria-hidden 与 aria-busy', () => {
    const { container } = render(<Skeleton variant="table-row" />);
    const root = container.firstElementChild as HTMLElement;
    expect(root.getAttribute('aria-hidden')).toBe('true');
    expect(root.getAttribute('aria-busy')).toBe('true');
  });

  it('EmptyState 通过标题建立区域名称', () => {
    render(<EmptyState title="还没有论文" />);
    expect(screen.getByRole('region', { name: '还没有论文' })).toBeTruthy();
  });

  it('Toast 错误态使用 alert', () => {
    toast('error', '保存失败', '请重试。');
    render(<Toast />);
    expect(screen.getByRole('alert').textContent).toContain('保存失败');
  });
});