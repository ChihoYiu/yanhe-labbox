import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import * as Dialog from '@radix-ui/react-dialog';
import { X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

interface RenameDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  label: string;
  initialValue: string;
  maxLength?: number;
  onSubmit: (value: string) => Promise<void>;
}

const FIELD_CLASS =
  'w-full rounded-sm border border-border bg-surface px-3 text-sm text-ink placeholder:text-ink-muted transition-colors duration-fast ease-standard hover:border-ink-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent-ring';

export function RenameDialog({
  open,
  onOpenChange,
  title,
  label,
  initialValue,
  maxLength = 120,
  onSubmit,
}: RenameDialogProps) {
  const inputId = useId();
  const errorId = useId();
  const inputRef = useRef<HTMLInputElement>(null);

  const [value, setValue] = useState(initialValue);
  const [touched, setTouched] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setValue(initialValue);
    setTouched(false);
    setPending(false);
    setError(null);
  }, [initialValue, open]);

  const trimmed = value.trim();
  const invalid = touched && !trimmed;

  function handleOpenChange(next: boolean) {
    if (pending) return;
    onOpenChange(next);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setTouched(true);
    if (!trimmed || pending) {
      inputRef.current?.focus();
      return;
    }
    setPending(true);
    setError(null);
    try {
      await onSubmit(trimmed);
      onOpenChange(false);
    } catch (cause) {
      setError(
        cause instanceof Error && cause.message
          ? cause.message
          : '重命名没有完成，请重试。',
      );
    } finally {
      setPending(false);
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={handleOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-overlay data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=open]:fade-in-0 data-[state=closed]:fade-out-0" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(420px,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 rounded-lg border border-border bg-surface p-5 shadow-md focus:outline-none data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=open]:fade-in-0 data-[state=closed]:fade-out-0 data-[state=open]:zoom-in-95 data-[state=closed]:zoom-out-95">
          <div className="flex items-start justify-between gap-4">
            <Dialog.Title className="text-lg text-ink">{title}</Dialog.Title>
            <Button
              variant="ghost"
              size="icon"
              className="-mr-1 -mt-1 h-8 w-8"
              aria-label="关闭"
              disabled={pending}
              onClick={() => handleOpenChange(false)}
            >
              <X className="h-4 w-4" aria-hidden />
            </Button>
          </div>

          <form onSubmit={handleSubmit} noValidate className="mt-4">
            <div className="flex items-baseline justify-between gap-3">
              <label htmlFor={inputId} className="text-sm font-medium text-ink">
                {label}
              </label>
              <span className="text-xs text-ink-muted nums">
                {value.length}/{maxLength}
              </span>
            </div>
            <input
              ref={inputRef}
              id={inputId}
              value={value}
              maxLength={maxLength}
              autoFocus
              autoComplete="off"
              aria-invalid={Boolean(invalid)}
              aria-describedby={invalid ? errorId : undefined}
              className={cn(
                FIELD_CLASS,
                'mt-2 h-10',
                invalid && 'border-error focus:border-error focus:ring-error',
              )}
              onChange={(event) => {
                setValue(event.target.value);
                if (!touched) setTouched(true);
              }}
              onBlur={() => setTouched(true)}
            />
            {invalid ? (
              <p id={errorId} role="alert" className="mt-1.5 text-xs text-error">
                名称不能为空。
              </p>
            ) : null}

            {error ? (
              <p role="alert" className="mt-2 text-xs leading-relaxed text-error">
                {error}
              </p>
            ) : null}

            <div className="mt-6 flex justify-end gap-2">
              <Button
                type="button"
                variant="secondary"
                disabled={pending}
                onClick={() => handleOpenChange(false)}
              >
                取消
              </Button>
              <Button type="submit" loading={pending}>
                保存
              </Button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}