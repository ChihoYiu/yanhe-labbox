import { useState, type FormEvent, type ReactNode } from 'react';
import { KeyRound } from 'lucide-react';
import { env } from '@/config/env';
import { Button } from '@/components/ui/button';

const TOKEN_KEY = 'labbox.auth.token';

export function AccessGate({ children }: { children: ReactNode }) {
  const [token, setToken] = useState('');
  const enabled = env.VITE_AUTH_MODE === 'bearer';
  if (!enabled) return <>{children}</>;

  let existing = '';
  try {
    existing = localStorage.getItem(TOKEN_KEY) ?? '';
  } catch {
    existing = '';
  }
  if (existing) return <>{children}</>;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = token.trim();
    if (!value) return;
    localStorage.setItem(TOKEN_KEY, value);
    window.location.reload();
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-bg px-4">
      <form
        onSubmit={submit}
        className="w-full max-w-sm border border-border bg-surface px-6 py-7 shadow-sm"
      >
        <KeyRound className="h-5 w-5 text-accent" aria-hidden />
        <h1 className="mt-3 font-serif text-2xl tracking-tight text-ink">输入演示访问码</h1>
        <p className="mt-2 text-xs leading-6 text-ink-secondary">
          本实例开启了访问码校验。输入组织者提供的访问码后即可进入研盒；访问码只保存在当前浏览器。
        </p>
        <input
          type="password"
          value={token}
          autoComplete="current-password"
          placeholder="访问码"
          aria-label="访问码"
          onChange={(event) => setToken(event.target.value)}
          className="mt-4 h-10 w-full rounded-sm border border-border bg-bg px-3 text-sm text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent-ring"
        />
        <Button type="submit" className="mt-4 w-full" disabled={!token.trim()}>
          进入研盒
        </Button>
      </form>
    </main>
  );
}
