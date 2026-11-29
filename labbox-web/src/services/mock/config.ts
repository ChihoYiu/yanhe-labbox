import type { ApiErrorCode } from '@/contracts/api';
import { env } from '@/config/env';

export interface MockConfig {
  minDelayMs: number;
  maxDelayMs: number;
  /** 0–1，单次请求随机失败的概率；0 表示稳定演示。 */
  failureRate: number;
  /** 调试用：下一次请求强制失败，消费后自动清空。 */
  nextError: ApiErrorCode | null;
}

const initialConfig: MockConfig = {
  minDelayMs: 200,
  maxDelayMs: 1200,
  failureRate: env.VITE_MOCK_FAILURE_RATE,
  nextError: null,
};

let currentConfig: MockConfig = { ...initialConfig };

export function getMockConfig(): MockConfig {
  return { ...currentConfig };
}

/** 运行时可改：自检页用它打开/关闭随机失败。 */
export function configureMock(patch: Partial<MockConfig>): MockConfig {
  currentConfig = {
    minDelayMs: Math.max(0, patch.minDelayMs ?? currentConfig.minDelayMs),
    maxDelayMs: Math.max(0, patch.maxDelayMs ?? currentConfig.maxDelayMs),
    failureRate: Math.min(1, Math.max(0, patch.failureRate ?? currentConfig.failureRate)),
    nextError:
      patch.nextError !== undefined ? patch.nextError : currentConfig.nextError,
  };
  if (currentConfig.maxDelayMs < currentConfig.minDelayMs) {
    currentConfig.maxDelayMs = currentConfig.minDelayMs;
  }
  return getMockConfig();
}

export function resetMockConfig(): MockConfig {
  currentConfig = { ...initialConfig };
  return getMockConfig();
}
