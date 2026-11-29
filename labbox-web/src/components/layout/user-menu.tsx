import { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, LogOut, RotateCcw, UserRound } from 'lucide-react';
import { env, isMockDataSource } from '@/config/env';
import { useWorkspace } from '@/stores/workspace';
import { useShortcut } from '@/hooks/use-shortcuts';
import { resetDemoData } from '@/lib/demo/seed';
import { cn } from '@/lib/utils';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { toast } from '@/components/ui/toast';

export function UserMenu() {
  const [open, setOpen] = useState(false);
  const [resetOpen, setResetOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const demoMode = useWorkspace((state) => state.demoMode);
  const setDemoMode = useWorkspace((state) => state.setDemoMode);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
    };
  }, [open]);

  useShortcut('escape', () => setOpen(false), { enabled: open });

  return (
    <div ref={rootRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="用户菜单"
        className="inline-flex h-9 items-center gap-1.5 rounded-sm px-1.5 text-ink-secondary transition-colors duration-fast ease-standard hover:bg-bg hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
      >
        <span className="flex h-6 w-6 items-center justify-center rounded-full border border-border bg-surface">
          <UserRound className="h-3.5 w-3.5" aria-hidden />
        </span>
        <ChevronDown
          className={cn(
            'hidden h-3 w-3 transition-transform duration-fast ease-standard sm:block',
            open && 'rotate-180',
          )}
          aria-hidden
        />
      </button>

      {open ? (
        <div
          role="menu"
          aria-label="用户菜单"
          className="absolute right-0 top-full z-50 mt-2 w-60 rounded-sm border border-border bg-surface p-1.5 shadow-md"
        >
          <div className="px-2.5 py-2">
            <p className="text-sm font-medium text-ink">演示用户</p>
            <p className="lab-mono mt-1 text-[10px] uppercase tracking-[0.08em] text-ink-muted">
              {demoMode
                ? '演示模式 · Mock 数据'
                : isMockDataSource
                  ? 'Mock 数据源 · 无需登录'
                  : '远端数据源 · 会话待接入'}
            </p>
          </div>

          <div className="my-1 h-px bg-border" aria-hidden />

          {isMockDataSource ? (
            <button
              type="button"
              role="menuitemcheckbox"
              aria-checked={demoMode}
              onClick={() => setDemoMode(!demoMode)}
              className="flex w-full items-center gap-2 rounded-sm px-2.5 py-2 text-left text-sm text-ink-secondary transition-colors duration-fast ease-standard hover:bg-bg hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
            >
              <span className="flex h-4 w-4 items-center justify-center rounded-sm border border-border">
                {demoMode ? <Check className="h-3 w-3 text-accent" aria-hidden /> : null}
              </span>
              演示模式
              <span className="ml-auto text-xs text-ink-muted">
                {demoMode ? '开' : '关'}
              </span>
            </button>
          ) : null}

          {!demoMode ? (
            <div className="flex items-center gap-2 px-2.5 py-2 text-xs text-ink-muted">
              <span
                className={cn(
                  'h-1.5 w-1.5 rounded-full',
                  isMockDataSource ? 'bg-success' : 'bg-accent',
                )}
                aria-hidden
              />
              数据源 · {env.VITE_DATA_SOURCE}
            </div>
          ) : null}

          {demoMode && isMockDataSource ? (
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                setOpen(false);
                setResetOpen(true);
              }}
              className="flex w-full items-center gap-2 rounded-sm px-2.5 py-2 text-left text-sm text-ink-secondary transition-colors duration-fast ease-standard hover:bg-bg hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden />
              重置演示数据
            </button>
          ) : null}

          <div className="my-1 h-px bg-border" aria-hidden />

          <button
            type="button"
            role="menuitem"
            disabled
            title="登录模块在后续里程碑接入"
            className="flex w-full items-center gap-2 rounded-sm px-2.5 py-2 text-left text-sm text-ink-muted disabled:cursor-not-allowed disabled:opacity-60"
          >
            <LogOut className="h-3.5 w-3.5" aria-hidden />
            退出登录
            <span className="ml-auto text-xs">后续接入</span>
          </button>
        </div>
      ) : null}

      <ConfirmDialog
        open={resetOpen}
        onOpenChange={setResetOpen}
        title="重置演示数据？"
        description="会恢复 Mock 种子、清除调试标记并刷新页面。当前会话里新建的盒子与导入的资料不会保留。"
        confirmLabel="重置并刷新"
        destructive
        onConfirm={async () => {
          resetDemoData();
          toast('success', '演示数据已重置', '页面即将刷新。');
          await new Promise((resolve) => window.setTimeout(resolve, 400));
          window.location.reload();
        }}
      />
    </div>
  );
}