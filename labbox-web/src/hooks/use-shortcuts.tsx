import { useEffect, useRef } from 'react';

export interface ShortcutOptions {
  /** 条件不满足时不触发；每次按键读取最新值。 */
  enabled?: boolean;
  /** 默认输入框内不触发；⌘/Ctrl 组合键或显式打开后仍可触发。 */
  allowInInput?: boolean;
}

type ShortcutHandler = (event: KeyboardEvent) => void;

interface Registration {
  combo: string;
  handler: ShortcutHandler;
  getOptions: () => ShortcutOptions;
}

const registrations = new Set<Registration>();

function tokenize(combo: string): string[] {
  return combo
    .toLowerCase()
    .split('+')
    .map((part) => part.trim())
    .filter(Boolean);
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  return Boolean(target.closest('input, textarea, select'));
}

function matches(event: KeyboardEvent, combo: string): boolean {
  const keys = tokenize(combo);
  const key = keys.pop();
  if (!key) return false;

  const wantsMod = keys.includes('mod');
  const wantsShift = keys.includes('shift');
  const wantsAlt = keys.includes('alt');
  const mod = event.metaKey || event.ctrlKey;

  if (wantsMod !== mod) return false;
  if (wantsShift !== event.shiftKey) return false;
  if (wantsAlt !== event.altKey) return false;

  const pressed = event.key.toLowerCase();
  if (key === '[') return pressed === '[' || event.code === 'BracketLeft';
  if (key === ']') return pressed === ']' || event.code === 'BracketRight';
  return pressed === key;
}

function handleKeyDown(event: KeyboardEvent) {
  if (event.defaultPrevented) return;
  const editable = isEditableTarget(event.target);

  for (const registration of registrations) {
    const options = registration.getOptions();
    if (options.enabled === false) continue;
    if (editable && !options.allowInInput) continue;
    if (!matches(event, registration.combo)) continue;

    event.preventDefault();
    registration.handler(event);
  }
}

/** 在 AppShell 挂载一次，全站共用一个 keydown 监听。 */
export function ShortcutsProvider() {
  useEffect(() => {
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, []);
  return null;
}

/**
 * 注册局部快捷键。组合键写法：`mod+k`、`mod+enter`、`escape`、`[`、`]`。
 * 输入框内默认不触发（⌘/Ctrl 组合除外）。
 */
export function useShortcut(
  combo: string,
  handler: ShortcutHandler,
  options: ShortcutOptions = {},
): void {
  const handlerRef = useRef(handler);
  const optionsRef = useRef(options);
  handlerRef.current = handler;
  optionsRef.current = options;

  useEffect(() => {
    const registration: Registration = {
      combo,
      handler: (event) => handlerRef.current(event),
      getOptions: () => optionsRef.current,
    };
    registrations.add(registration);
    return () => {
      registrations.delete(registration);
    };
  }, [combo]);
}
