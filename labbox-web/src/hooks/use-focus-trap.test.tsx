import { fireEvent, render, screen } from '@testing-library/react';
import { useRef } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { useFocusTrap } from './use-focus-trap';

function Harness({ active, onClose }: { active: boolean; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useFocusTrap(active, ref, onClose);
  return (
    <div ref={ref} tabIndex={-1}>
      <button type="button">第一项</button>
      <button type="button">第二项</button>
    </div>
  );
}

describe('useFocusTrap', () => {
  it('打开时聚焦首个元素，Tab 在容器内循环', () => {
    const onClose = vi.fn();
    const { rerender } = render(
      <>
        <button type="button">触发</button>
        <Harness active={false} onClose={onClose} />
      </>,
    );
    const trigger = screen.getByRole('button', { name: '触发' });
    trigger.focus();

    rerender(
      <>
        <button type="button">触发</button>
        <Harness active onClose={onClose} />
      </>,
    );
    const first = screen.getByRole('button', { name: '第一项' });
    const second = screen.getByRole('button', { name: '第二项' });
    expect(document.activeElement).toBe(first);

    second.focus();
    fireEvent.keyDown(document, { key: 'Tab' });
    expect(document.activeElement).toBe(first);

    first.focus();
    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true });
    expect(document.activeElement).toBe(second);

    rerender(
      <>
        <button type="button">触发</button>
        <Harness active={false} onClose={onClose} />
      </>,
    );
    expect(document.activeElement).toBe(trigger);
  });

  it('Escape 触发关闭回调', () => {
    const onClose = vi.fn();
    render(<Harness active onClose={onClose} />);
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});