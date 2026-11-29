import { useRef, useState, type FormEvent } from 'react';
import * as Dialog from '@radix-ui/react-dialog';
import { useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { X } from 'lucide-react';
import { services } from '@/services';
import { unwrap } from '@/lib/errors';
import { getApiErrorCopy, type ApiErrorCopy } from '@/lib/api-error-copy';
import { Button } from '@/components/ui/button';
import { ErrorState } from '@/components/ui/error-state';
import { toast } from '@/components/ui/toast';
import { cn } from '@/lib/utils';

const MIN_SUBMIT_MS = 300;
const NAME_MAX = 60;
const DESCRIPTION_MAX = 200;

const TEMPLATE = {
  name: '钙钛矿太阳能电池稳定性',
  description:
    '比较文献与本实验室加速老化数据，判断 T80 寿命是否可比，再决定能否合并拟合。',
};

const FIELD_CLASS =
  'w-full rounded-sm border border-border bg-surface px-3 text-sm text-ink placeholder:text-ink-muted transition-colors duration-fast ease-standard hover:border-ink-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent-ring';

interface CreateBoxSheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function CreateBoxSheet({ open, onOpenChange }: CreateBoxSheetProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const nameRef = useRef<HTMLInputElement>(null);

  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [template, setTemplate] = useState(false);
  const [touched, setTouched] = useState(false);
  const [pending, setPending] = useState(false);
  const [submitError, setSubmitError] = useState<ApiErrorCopy | null>(null);

  const trimmedName = name.trim();
  const nameError = touched && !trimmedName ? '请填写课题名称。' : null;

  function handleOpenChange(next: boolean) {
    if (pending) return;
    onOpenChange(next);
  }

  function handleTemplateChange(checked: boolean) {
    setTemplate(checked);
    if (checked) {
      setName(TEMPLATE.name);
      setDescription(TEMPLATE.description);
      setTouched(true);
      return;
    }
    if (name === TEMPLATE.name) setName('');
    if (description === TEMPLATE.description) setDescription('');
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setTouched(true);
    setSubmitError(null);
    if (!trimmedName || pending) {
      nameRef.current?.focus();
      return;
    }

    setPending(true);
    const startedAt = Date.now();
    try {
      const box = await services.boxes
        .createBox({ name: trimmedName, description: description.trim() })
        .then(unwrap);

      const remaining = MIN_SUBMIT_MS - (Date.now() - startedAt);
      if (remaining > 0) {
        await new Promise((resolve) => window.setTimeout(resolve, remaining));
      }

      queryClient.setQueryData(['box', box.id], box);
      void queryClient.invalidateQueries({ queryKey: ['boxes'] });
      toast('success', '课题盒子已创建', box.name);
      onOpenChange(false);
      navigate(`/box/${box.id}`);
    } catch (cause) {
      setSubmitError(getApiErrorCopy(cause));
    } finally {
      setPending(false);
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={handleOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-overlay data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=closed]:animate-out data-[state=closed]:fade-out-0" />
        <Dialog.Content
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            nameRef.current?.focus();
          }}
          className="fixed inset-y-0 right-0 z-50 flex w-[min(440px,100vw)] flex-col border-l border-border bg-surface shadow-md focus:outline-none data-[state=open]:animate-in data-[state=open]:slide-in-from-right data-[state=closed]:animate-out data-[state=closed]:slide-out-to-right data-[state=closed]:duration-150"
        >
          <header className="flex items-start justify-between gap-4 border-b border-border px-6 py-5">
            <div>
              <Dialog.Title className="font-serif text-xl leading-tight tracking-tight text-ink">
                新建课题盒子
              </Dialog.Title>
              <Dialog.Description className="mt-1.5 text-sm leading-relaxed text-ink-secondary">
                一个盒子收拢一个课题的论文、数据与分析，之后可以随时补充。
              </Dialog.Description>
            </div>
            <Button
              variant="ghost"
              size="icon"
              className="-mr-2 -mt-1 h-8 w-8 shrink-0"
              aria-label="关闭"
              disabled={pending}
              onClick={() => handleOpenChange(false)}
            >
              <X className="h-4 w-4" aria-hidden />
            </Button>
          </header>

          <form onSubmit={handleSubmit} noValidate className="flex min-h-0 flex-1 flex-col">
            <div className="flex-1 space-y-5 overflow-y-auto px-6 py-6">
              <div>
                <div className="flex items-baseline justify-between gap-3">
                  <label htmlFor="box-name" className="text-sm font-medium text-ink">
                    名称 <span className="text-error">*</span>
                  </label>
                  <span className="text-xs text-ink-muted nums">
                    {name.length}/{NAME_MAX}
                  </span>
                </div>
                <input
                  ref={nameRef}
                  id="box-name"
                  name="name"
                  value={name}
                  maxLength={NAME_MAX}
                  autoComplete="off"
                  placeholder="例如：钙钛矿太阳能电池稳定性"
                  aria-invalid={Boolean(nameError)}
                  aria-describedby={nameError ? 'box-name-error' : 'box-name-hint'}
                  className={cn(
                    FIELD_CLASS,
                    'mt-2 h-10',
                    nameError && 'border-error focus:border-error focus:ring-error',
                  )}
                  onChange={(event) => {
                    setName(event.target.value);
                    if (!touched) setTouched(true);
                  }}
                  onBlur={() => setTouched(true)}
                />
                {nameError ? (
                  <p id="box-name-error" role="alert" className="mt-1.5 text-xs text-error">
                    {nameError}
                  </p>
                ) : (
                  <p id="box-name-hint" className="mt-1.5 text-xs text-ink-muted">
                    建议用研究对象或问题命名，之后可以修改。
                  </p>
                )}
              </div>

              <div>
                <div className="flex items-baseline justify-between gap-3">
                  <label htmlFor="box-description" className="text-sm font-medium text-ink">
                    描述
                    <span className="ml-1 text-xs font-normal text-ink-muted">可选</span>
                  </label>
                  <span className="text-xs text-ink-muted nums">
                    {description.length}/{DESCRIPTION_MAX}
                  </span>
                </div>
                <textarea
                  id="box-description"
                  name="description"
                  value={description}
                  maxLength={DESCRIPTION_MAX}
                  rows={4}
                  placeholder="这个课题想回答什么？打算比较哪些条件或资料？"
                  className={cn(FIELD_CLASS, 'mt-2 min-h-[108px] resize-y py-2 leading-relaxed')}
                  onChange={(event) => setDescription(event.target.value)}
                />
                {description.length === 0 ? (
                  <p className="mt-1.5 text-xs text-ink-muted">
                    写清目标与比较条件，之后更容易判断资料是否可比。
                  </p>
                ) : null}
              </div>

              <label
                htmlFor="box-template"
                className="flex cursor-pointer items-start gap-3 rounded-lg border border-border bg-bg px-3.5 py-3 transition-colors duration-fast ease-standard hover:border-ink-muted"
              >
                <input
                  id="box-template"
                  type="checkbox"
                  checked={template}
                  style={{ accentColor: 'var(--accent)' }}
                  className="focus-ring mt-0.5 h-4 w-4 shrink-0"
                  onChange={(event) => handleTemplateChange(event.target.checked)}
                />
                <span className="min-w-0">
                  <span className="block text-sm font-medium text-ink">从演示模板创建</span>
                  <span className="mt-0.5 block text-xs leading-relaxed text-ink-secondary">
                    预填演示课题的名称与简介。盒子创建后是空的，论文与数据仍需自行导入。
                  </span>
                </span>
              </label>

              {submitError ? (
                <ErrorState
                  variant="card"
                  title={submitError.title}
                  reason={submitError.reason}
                  hint={submitError.hint}
                />
              ) : null}
            </div>

            <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-6 py-4">
              <p className="text-xs text-ink-muted">创建后会自动进入工作台。</p>
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="secondary"
                  disabled={pending}
                  onClick={() => handleOpenChange(false)}
                >
                  取消
                </Button>
                <Button type="submit" loading={pending}>
                  创建盒子
                </Button>
              </div>
            </footer>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}