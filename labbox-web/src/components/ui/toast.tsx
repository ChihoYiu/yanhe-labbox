import { AnimatePresence, motion } from 'framer-motion';
import { CheckCircle2, CircleAlert, Info, TriangleAlert, X } from 'lucide-react';
import { create } from 'zustand';
import { Button } from '@/components/ui/button';
import { DURATION, EASE_STANDARD } from '@/lib/motion';

export type ToastVariant = 'success' | 'warn' | 'error' | 'info';

export interface ToastItem {
  id: string;
  variant: ToastVariant;
  title: string;
  description?: string;
}

interface ToastState {
  items: ToastItem[];
  push: (input: Omit<ToastItem, 'id'>) => string;
  dismiss: (id: string) => void;
}

let toastSequence = 0;

const useToastStore = create<ToastState>((set) => ({
  items: [],
  push: (input) => {
    toastSequence += 1;
    const id = `toast-${toastSequence}`;
    set((state) => ({ items: [...state.items, { ...input, id }] }));
    window.setTimeout(() => {
      set((state) => ({ items: state.items.filter((item) => item.id !== id) }));
    }, 4200);
    return id;
  },
  dismiss: (id) =>
    set((state) => ({ items: state.items.filter((item) => item.id !== id) })),
}));

export function toast(
  variant: ToastVariant,
  title: string,
  description?: string,
): string {
  return useToastStore.getState().push({ variant, title, description });
}

const ICONS = {
  success: CheckCircle2,
  warn: TriangleAlert,
  error: CircleAlert,
  info: Info,
} as const;

const ICON_STYLES = {
  success: 'text-success',
  warn: 'text-warn',
  error: 'text-error',
  info: 'text-accent',
} as const;

export function Toast() {
  const items = useToastStore((state) => state.items);
  const dismiss = useToastStore((state) => state.dismiss);

  return (
    <div
      aria-live="polite"
      className="pointer-events-none fixed bottom-5 right-5 z-[60] flex w-[min(360px,calc(100vw-2rem))] flex-col gap-2"
    >
      <AnimatePresence initial={false}>
        {items.map((item) => {
          const Icon = ICONS[item.variant];
          return (
            <motion.div
              key={item.id}
              role={item.variant === 'error' ? 'alert' : 'status'}
              aria-atomic="true"
              layout
              initial={{ opacity: 0, y: 8, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 4, scale: 0.98 }}
              transition={{ duration: DURATION.base, ease: EASE_STANDARD }}
              className="pointer-events-auto flex items-start gap-3 rounded-sm border border-border bg-surface px-3.5 py-3 shadow-md"
            >
              <Icon
                className={`mt-0.5 h-4 w-4 shrink-0 ${ICON_STYLES[item.variant]}`}
                aria-hidden
              />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-ink">{item.title}</p>
                {item.description ? (
                  <p className="mt-0.5 text-xs leading-relaxed text-ink-secondary">
                    {item.description}
                  </p>
                ) : null}
              </div>
              <Button
                variant="ghost"
                size="icon"
                className="-mr-1 -mt-1 h-7 w-7"
                aria-label="关闭通知"
                onClick={() => dismiss(item.id)}
              >
                <X className="h-3.5 w-3.5" aria-hidden />
              </Button>
            </motion.div>
          );
        })}
      </AnimatePresence>
    </div>
  );
}