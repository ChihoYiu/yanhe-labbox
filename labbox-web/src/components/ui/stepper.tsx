import { Check, Circle, CircleDot } from 'lucide-react';
import { cn } from '@/lib/utils';

export type StepStatus = 'done' | 'current' | 'upcoming';

export interface StepItem {
  title: string;
  description?: string;
  status: StepStatus;
}

interface StepperProps {
  steps: StepItem[];
  className?: string;
}

const ICONS = {
  done: Check,
  current: CircleDot,
  upcoming: Circle,
} as const;

const CIRCLE_STYLES: Record<StepStatus, string> = {
  done: 'border-success-border bg-success-soft text-success',
  current: 'border-accent-border bg-accent-soft text-accent',
  upcoming: 'border-border bg-surface text-ink-muted',
};

export function Stepper({ steps, className }: StepperProps) {
  return (
    <ol className={cn('flex flex-col', className)}>
      {steps.map((step, index) => {
        const Icon = ICONS[step.status];
        const isLast = index === steps.length - 1;
        return (
          <li key={step.title} className="flex items-stretch gap-3">
            <div className="flex flex-col items-center">
              <span
                className={cn(
                  'flex h-6 w-6 shrink-0 items-center justify-center rounded-full border',
                  CIRCLE_STYLES[step.status],
                )}
              >
                <Icon className="h-3.5 w-3.5" aria-hidden />
              </span>
              {!isLast ? (
                <span className="my-1 w-px flex-1 bg-border" aria-hidden />
              ) : null}
            </div>
            <div className={cn(isLast ? 'pb-0' : 'pb-6')}>
              <p
                className={cn(
                  'text-sm font-medium',
                  step.status === 'upcoming' ? 'text-ink-muted' : 'text-ink',
                )}
                aria-current={step.status === 'current' ? 'step' : undefined}
              >
                {step.title}
              </p>
              {step.description ? (
                <p className="mt-1 text-xs leading-relaxed text-ink-secondary">
                  {step.description}
                </p>
              ) : null}
            </div>
          </li>
        );
      })}
    </ol>
  );
}