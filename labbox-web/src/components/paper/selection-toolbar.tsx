import { useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { AnimatePresence, motion } from 'framer-motion';
import { Languages, MessageSquare, Quote } from 'lucide-react';
import { EASE_STANDARD } from '@/lib/motion';
import { useShortcut } from '@/hooks/use-shortcuts';
import { cn } from '@/lib/utils';

export interface SelectionToolbarState {
  pid: string;
  excerpt: string;
  top: number;
  left: number;
}

interface SelectionToolbarProps {
  state: SelectionToolbarState | null;
  canTranslate: boolean;
  onTranslate: () => void;
  onAsk: () => void;
  onQuote: () => void;
  onClose: () => void;
}

const WIDTH = 268;

export function SelectionToolbar({
  state,
  canTranslate,
  onTranslate,
  onAsk,
  onQuote,
  onClose,
}: SelectionToolbarProps) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!state) return;
    const onPointerDown = (event: PointerEvent) => {
      if (!ref.current?.contains(event.target as Node)) onClose();
    };
    const onScroll = () => onClose();
    window.addEventListener('pointerdown', onPointerDown);
    window.addEventListener('scroll', onScroll, true);
    return () => {
      window.removeEventListener('pointerdown', onPointerDown);
      window.removeEventListener('scroll', onScroll, true);
    };
  }, [state, onClose]);

  useShortcut('escape', onClose, { enabled: Boolean(state) });

  const itemClass =
    'inline-flex h-8 items-center gap-1.5 rounded-sm px-2.5 text-xs text-ink-secondary transition-colors duration-fast ease-standard hover:bg-bg hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring';

  return createPortal(
    <AnimatePresence>
      {state ? (
        <motion.div
          ref={ref}
          role="toolbar"
          aria-label="段落操作"
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: 4 }}
          transition={{ duration: 0.15, ease: EASE_STANDARD }}
          style={{
            position: 'fixed',
            top: state.top,
            left: Math.max(8, Math.min(state.left, window.innerWidth - WIDTH - 8)),
            width: WIDTH,
          }}
          className="z-[60] flex items-center gap-0.5 rounded-md border border-border bg-surface p-1 shadow-md"
        >
          {canTranslate ? (
            <button type="button" className={itemClass} onClick={onTranslate}>
              <Languages className="h-3.5 w-3.5" aria-hidden />
              翻译本段
            </button>
          ) : null}
          <button type="button" className={itemClass} onClick={onAsk}>
            <MessageSquare className="h-3.5 w-3.5" aria-hidden />
            提问本段
          </button>
          <button
            type="button"
            className={cn(itemClass, 'ml-auto')}
            onClick={onQuote}
          >
            <Quote className="h-3.5 w-3.5" aria-hidden />
            引用
          </button>
        </motion.div>
      ) : null}
    </AnimatePresence>,
    document.body,
  );
}
