import { Outlet } from 'react-router-dom';
import { AppHeader } from '@/components/layout/app-header';
import { NetworkBanner } from '@/components/ui/network-banner';
import { Toast } from '@/components/ui/toast';
import { ShortcutsProvider } from '@/hooks/use-shortcuts';
import { usePublicDemo } from '@/hooks/use-public-demo';

export function AppShell() {
  const publicDemo = usePublicDemo();
  return (
    <div className="flex h-dvh flex-col overflow-hidden bg-bg">
      <ShortcutsProvider />
      <a
        href="#main"
        className="lab-mono sr-only rounded-sm bg-surface px-3 py-2 text-[10px] uppercase tracking-[0.12em] text-ink focus:not-sr-only focus:absolute focus:left-4 focus:top-3 focus:z-[70] focus:ring-2 focus:ring-accent-ring"
      >
        跳到主要内容
      </a>

      <AppHeader />
      <NetworkBanner />
      {publicDemo ? (
        <div className="border-b border-border bg-accent-soft px-4 py-1.5 text-center text-[11px] text-ink-secondary">
          公开演示 · 仅开放浏览与问答；新建、上传、编辑和删除已关闭
        </div>
      ) : null}

      <div id="main" tabIndex={-1} className="flex min-h-0 flex-1 flex-col outline-none">
        <Outlet />
      </div>

      <Toast />
    </div>
  );
}