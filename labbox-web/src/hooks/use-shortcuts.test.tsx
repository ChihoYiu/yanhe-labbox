import { fireEvent, render, screen } from '@testing-library/react';
import { useState } from 'react';
import { describe, expect, it } from 'vitest';
import { ShortcutsProvider, useShortcut } from './use-shortcuts';

function Harness() {
  const [count, setCount] = useState(0);
  useShortcut('[', () => setCount((value) => value + 1));
  useShortcut('mod+enter', () => setCount((value) => value + 10), {
    allowInInput: true,
  });
  useShortcut('escape', () => setCount((value) => value + 100));
  return (
    <div>
      <input aria-label="输入" />
      <button type="button">按钮</button>
      <output data-testid="count">{count}</output>
    </div>
  );
}

function setup() {
  render(
    <>
      <ShortcutsProvider />
      <Harness />
    </>,
  );
  return {
    input: screen.getByLabelText('输入'),
    button: screen.getByRole('button', { name: '按钮' }),
    count: () => screen.getByTestId('count').textContent,
  };
}

describe('useShortcut', () => {
  it('输入框内不触发普通单键快捷键', () => {
    const { input, count } = setup();
    fireEvent.keyDown(input, { key: '[' });
    expect(count()).toBe('0');
  });

  it('输入框内允许 ⌘/Ctrl+Enter', () => {
    const { input, count } = setup();
    fireEvent.keyDown(input, { key: 'Enter', metaKey: true });
    expect(count()).toBe('10');
  });

  it('输入框内不触发 Escape', () => {
    const { input, count } = setup();
    fireEvent.keyDown(input, { key: 'Escape' });
    expect(count()).toBe('0');
  });

  it('焦点在普通元素上时按组合键触发', () => {
    const { button, count } = setup();
    fireEvent.keyDown(button, { key: '[' });
    fireEvent.keyDown(button, { key: ']' });
    expect(count()).toBe('1');
    fireEvent.keyDown(button, { key: 'Escape' });
    expect(count()).toBe('101');
  });
});