import { DEMO_BOX_ID } from '@/services';
import { configureMock, resetMockDb } from '@/services/mock';
import { db } from '@/services/mock/state';
import { clearDebugFlags } from '@/lib/debug/flags';

const DEMO_DELAY = { minDelayMs: 200, maxDelayMs: 400, failureRate: 0 };

/**
 * 演示模式启动时调用：只在演示盒子缺失时重建种子，重复调用不会重复写入。
 */
export function seedDemoData(): void {
  if (!db.boxes.some((box) => box.id === DEMO_BOX_ID)) {
    resetMockDb();
  }
  configureMock(DEMO_DELAY);
}

/** 一键重置：恢复 Mock 种子、演示延迟与调试标记；页面由调用方负责刷新。 */
export function resetDemoData(): void {
  resetMockDb();
  configureMock({ ...DEMO_DELAY, nextError: null });
  clearDebugFlags();
}
