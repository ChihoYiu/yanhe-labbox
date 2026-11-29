import { beforeEach, describe, expect, it } from 'vitest';
import { consumeDebugFlag, clearDebugFlags, setDebugFlag } from './flags';

describe('debug flags', () => {
  beforeEach(() => {
    clearDebugFlags();
  });

  it('读取后立即删除，保证一次性触发', () => {
    setDebugFlag('csv-error', 'CSV_TOO_LARGE');
    expect(consumeDebugFlag('csv-error')).toBe('CSV_TOO_LARGE');
    expect(consumeDebugFlag('csv-error')).toBeNull();
  });

  it('clearDebugFlags 清空所有调试键', () => {
    setDebugFlag('open-upload', '1');
    setDebugFlag('csv-error', 'INVALID_CSV');
    clearDebugFlags();
    expect(consumeDebugFlag('open-upload')).toBeNull();
    expect(consumeDebugFlag('csv-error')).toBeNull();
  });
});
