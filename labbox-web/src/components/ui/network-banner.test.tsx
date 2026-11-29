import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { NetworkBanner } from './network-banner';
import { Toast } from './toast';

const networkState = vi.hoisted(() => ({ online: true }));

vi.mock('@/hooks/use-online', () => ({
  useOnline: () => networkState.online,
}));

describe('NetworkBanner', () => {
  beforeEach(() => {
    networkState.online = true;
  });

  it('离线时显示等待恢复文案', () => {
    networkState.online = false;
    render(<NetworkBanner />);
    expect(screen.getByRole('status').textContent).toContain(
      '网络已断开，正在等待恢复',
    );
  });

  it('在线时不渲染横幅', () => {
    render(<NetworkBanner />);
    expect(screen.queryByText('网络已断开，正在等待恢复')).toBeNull();
  });

  it('forceVisible 用于设计系统验收', () => {
    render(<NetworkBanner forceVisible />);
    expect(screen.getByText('网络已断开，正在等待恢复')).toBeTruthy();
  });

  it('从离线恢复到在线时提示网络已恢复', async () => {
    networkState.online = false;
    const { rerender } = render(
      <>
        <NetworkBanner />
        <Toast />
      </>,
    );
    expect(screen.getByText('网络已断开，正在等待恢复')).toBeTruthy();

    networkState.online = true;
    rerender(
      <>
        <NetworkBanner />
        <Toast />
      </>,
    );

    expect(await screen.findByText('网络已恢复')).toBeTruthy();
  });
});