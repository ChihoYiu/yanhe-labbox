import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ERROR_CODE_COPY } from '@/lib/copy/error-codes';
import { useWorkspace } from '@/stores/workspace';
import { ErrorState, type ErrorStateVariant } from './error-state';

describe('ErrorState', () => {
  beforeEach(() => {
    useWorkspace.setState({ demoMode: false });
  });

  it('已知错误码使用中心文案', () => {
    const copy = ERROR_CODE_COPY.FILE_TOO_LARGE;
    render(<ErrorState code="FILE_TOO_LARGE" />);
    expect(screen.getByText(copy.title)).toBeTruthy();
    expect(screen.getByText(copy.message)).toBeTruthy();
    expect(screen.getByText(copy.hint)).toBeTruthy();
  });

  it('未知错误码回退到调用方传入的 reason', () => {
    render(<ErrorState code="SOMETHING_NEW" reason="后端返回的新说明" />);
    expect(screen.getByText('加载失败')).toBeTruthy();
    expect(screen.getByText('后端返回的新说明')).toBeTruthy();
  });

  it('有错误码时可展开查看详情', () => {
    render(<ErrorState code="INTERNAL" details="trace-123" />);
    expect(screen.getByText('查看错误码与详情')).toBeTruthy();
    expect(screen.getByText(/错误码：INTERNAL/)).toBeTruthy();
    expect(screen.getByText(/trace-123/)).toBeTruthy();
  });

  it('retryable=false 时不渲染重试按钮', () => {
    const onRetry = vi.fn();
    render(<ErrorState code="NOT_FOUND" onRetry={onRetry} retryable={false} />);
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('点击重试触发回调', () => {
    const onRetry = vi.fn();
    render(<ErrorState code="INTERNAL" onRetry={onRetry} />);
    fireEvent.click(screen.getByRole('button', { name: /重试/ }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it('retrying 时按钮禁用并显示加载态', () => {
    render(<ErrorState code="INTERNAL" onRetry={vi.fn()} retrying />);
    expect((screen.getByRole('button') as HTMLButtonElement).disabled).toBe(true);
  });

  it('三种 variant 都提供 alert 语义', () => {
    const variants: ErrorStateVariant[] = ['card', 'full', 'inline'];
    for (const variant of variants) {
      const { unmount } = render(<ErrorState variant={variant} code="INTERNAL" />);
      expect(screen.getByRole('alert')).toBeTruthy();
      unmount();
    }
  });
});