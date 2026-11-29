/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string;
  readonly VITE_DATA_SOURCE?: string;
  readonly VITE_DEMO_MODE?: string;
  readonly VITE_SENTRY_DSN?: string;
  readonly VITE_AUTH_MODE?: string;
  readonly VITE_MOCK_FAILURE_RATE?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}