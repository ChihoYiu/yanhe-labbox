import type * as SentryModule from '@sentry/react';
import { env } from '@/config/env';

type SentryApi = typeof SentryModule;

let sentry: SentryApi | null = null;
let initializing: Promise<void> | null = null;

/** 只有生产环境配置了 DSN 才加载 SDK，避免把 Sentry 打进首屏。 */
export function initSentry(): Promise<void> {
  if (!import.meta.env.PROD || !env.VITE_SENTRY_DSN) return Promise.resolve();
  if (initializing) return initializing;

  initializing = import('@sentry/react').then((module) => {
    module.init({
      dsn: env.VITE_SENTRY_DSN,
      environment: import.meta.env.MODE,
      tracesSampleRate: 0.1,
      sendDefaultPii: false,
    });
    sentry = module;
  });
  return initializing;
}

export function reportError(
  error: unknown,
  context?: Record<string, unknown>,
): void {
  if (!sentry?.getClient()) return;
  sentry.captureException(error, { extra: context });
}
