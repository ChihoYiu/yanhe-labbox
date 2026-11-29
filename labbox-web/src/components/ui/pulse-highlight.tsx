import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';

interface PulseHighlightProps {
  children: ReactNode;
  trigger?: number;
  className?: string;
}

export function PulseHighlight({ children, trigger = 0, className }: PulseHighlightProps) {
  return (
    <span
      key={trigger}
      className={cn('pulse-highlight inline-block rounded-sm', className)}
    >
      {children}
    </span>
  );
}