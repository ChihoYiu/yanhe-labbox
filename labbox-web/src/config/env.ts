import { parseEnv, type EnvConfig } from './env.schema';

const result = parseEnv({
  VITE_API_BASE_URL: import.meta.env.VITE_API_BASE_URL,
  VITE_DATA_SOURCE: import.meta.env.VITE_DATA_SOURCE,
  VITE_DEMO_MODE: import.meta.env.VITE_DEMO_MODE,
  VITE_SENTRY_DSN: import.meta.env.VITE_SENTRY_DSN,
  VITE_AUTH_MODE: import.meta.env.VITE_AUTH_MODE,
  VITE_PUBLIC_DEMO: import.meta.env.VITE_PUBLIC_DEMO,
  VITE_PUBLIC_DEMO_NOTICE: import.meta.env.VITE_PUBLIC_DEMO_NOTICE,
  VITE_MOCK_FAILURE_RATE: import.meta.env.VITE_MOCK_FAILURE_RATE,
});

if (!result.ok) {
  throw new Error(result.error);
}

export const env: EnvConfig = result.env;

/** 唯一 API 根地址来源；服务层与 lib/api.ts 都从这里取，不允许在组件里写地址。 */
export const API_BASE_URL = env.VITE_API_BASE_URL;

export const isMockDataSource = env.VITE_DATA_SOURCE === 'mock';
export const isDemoMode = env.VITE_DEMO_MODE;
export const isPublicDemo = env.VITE_PUBLIC_DEMO;
export const isPublicDemoNotice = env.VITE_PUBLIC_DEMO_NOTICE;
