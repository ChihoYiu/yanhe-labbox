import { z } from 'zod';

const emptyToUndefined = (value: unknown) =>
  value === '' || value == null ? undefined : value;

const optionalUrl = z.preprocess(
  emptyToUndefined,
  z.string().url('必须是合法 URL').optional(),
);

export const envSchema = z
  .object({
    VITE_API_BASE_URL: z.preprocess(
      emptyToUndefined,
      z
        .string()
        .url('必须是合法 URL（例如 http://localhost:8787）')
        .default('http://localhost:8787'),
    ),
    VITE_DATA_SOURCE: z.enum(['mock', 'http'], {
      errorMap: () => ({ message: '只支持 mock 或 http' }),
    }),
    VITE_DEMO_MODE: z
      .enum(['true', 'false'], {
        errorMap: () => ({ message: '只支持 true 或 false' }),
      })
      .transform((value) => value === 'true'),
    VITE_SENTRY_DSN: optionalUrl,
    VITE_AUTH_MODE: z.enum(['none', 'bearer'], {
      errorMap: () => ({ message: '只支持 none 或 bearer' }),
    }),
    VITE_PUBLIC_DEMO: z
      .enum(['true', 'false'])
      .default('false')
      .transform((value) => value === 'true'),
    VITE_PUBLIC_DEMO_NOTICE: z
      .enum(['true', 'false'])
      .default('false')
      .transform((value) => value === 'true'),
    VITE_MOCK_FAILURE_RATE: z.preprocess(
      emptyToUndefined,
      z.coerce
        .number({ invalid_type_error: '必须是 0 到 1 之间的数字' })
        .min(0, '不能小于 0')
        .max(1, '不能大于 1')
        .default(0),
    ),
  })
  .superRefine((value, context) => {
    if (value.VITE_DEMO_MODE && value.VITE_DATA_SOURCE !== 'mock') {
      context.addIssue({
        code: z.ZodIssueCode.custom,
        path: ['VITE_DATA_SOURCE'],
        message: '演示模式必须使用 mock 数据源',
      });
    }
  });

export type EnvConfig = z.infer<typeof envSchema>;

export type EnvParseResult =
  | { ok: true; env: EnvConfig }
  | { ok: false; error: string };

export function parseEnv(raw: Record<string, string | undefined>): EnvParseResult {
  const result = envSchema.safeParse(raw);
  if (result.success) {
    return { ok: true, env: result.data };
  }

  const issues = result.error.issues
    .map((issue) => `  · ${issue.path.join('.') || '(root)'}：${issue.message}`)
    .join('\n');

  return {
    ok: false,
    error: `环境变量校验失败，请检查 .env.* 或 Vercel 环境变量：\n${issues}`,
  };
}
