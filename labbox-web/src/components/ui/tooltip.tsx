import { useId, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { cn } from '@/lib/utils';

interface TooltipProps {
  label: string;
  side?: 'right' | 'top';
  children: ReactNode;
  className?: string;
}

interface Position {
  top: number;
  left: number;
  transform: string;
}

/** 轻量 tooltip：portal 到 body，避免被折叠栏的 overflow 裁掉。 */
export function Tooltip({ label, side = 'right', children, className }: TooltipProps) {
  const id = useId();
  const anchorRef = useRef<HTMLSpanElement>(null);
  const [position, setPosition] = useState<Position | null>(null);

  const show = () => {
    const rect = anchorRef.current?.getBoundingClientRect();
    if (!rect) return;
    if (side === 'right') {
      setPosition({
        top: rect.top + rect.height / 2,
        left: rect.right + 8,
        transform: 'translateY(-50%)',
      });
    } else {
      setPosition({
        top: rect.top - 8,
        left: rect.left + rect.width / 2,
        transform: 'translate(-50%, -100%)',
      });
    }
  };

  const hide = () => setPosition(null);

  return (
    <span
      ref={anchorRef}
      className={cn('inline-flex', className)}
      onMouseEnter={show}
      onMouseLeave={hide}
      onFocusCapture={show}
      onBlurCapture={hide}
      aria-describedby={position ? id : undefined}
    >
      {children}
      {position
        ? createPortal(
            <span
              id={id}
              role="tooltip"
              style={position}
              className="pointer-events-none fixed z-[80] whitespace-nowrap rounded-sm border border-border bg-surface px-2 py-1 text-xs text-ink shadow-sm"
            >
              {label}
            </span>,
            document.body,
          )
        : null}
    </span>
  );
}