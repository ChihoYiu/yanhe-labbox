const PREFIX = 'labbox.debug.';

export function setDebugFlag(name: string, value: string): void {
  if (typeof localStorage === 'undefined') return;
  localStorage.setItem(`${PREFIX}${name}`, value);
}

/** 读取后立即删除，保证一次性触发。 */
export function consumeDebugFlag(name: string): string | null {
  if (typeof localStorage === 'undefined') return null;
  const key = `${PREFIX}${name}`;
  const value = localStorage.getItem(key);
  if (value !== null) localStorage.removeItem(key);
  return value;
}

export function clearDebugFlags(): void {
  if (typeof localStorage === 'undefined') return;
  const keys: string[] = [];
  for (let index = 0; index < localStorage.length; index += 1) {
    const key = localStorage.key(index);
    if (key?.startsWith(PREFIX)) keys.push(key);
  }
  keys.forEach((key) => localStorage.removeItem(key));
}
