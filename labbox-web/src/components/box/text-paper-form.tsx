import { useEffect, useRef, useState, type FormEvent } from 'react';
import { services } from '@/services';
import { unwrap } from '@/lib/errors';
import { getApiErrorCopy, type ApiErrorCopy } from '@/lib/api-error-copy';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import {
  FIELD_CLASS,
  ImportErrorNotice,
  SOURCE_MAX,
  TITLE_MAX,
  isHttpUrl,
  type PaperImportFormProps,
} from './paper-import-shared';

export function TextPaperForm({
  box_id,
  onPendingChange,
  onImported,
  onCancel,
}: PaperImportFormProps) {
  const titleRef = useRef<HTMLInputElement>(null);
  const textRef = useRef<HTMLTextAreaElement>(null);
  const [title, setTitle] = useState('');
  const [source_url, setSourceUrl] = useState('');
  const [text, setText] = useState('');
  const [touched, setTouched] = useState(false);
  const [pending, setPending] = useState(false);
  const [errorCopy, setErrorCopy] = useState<ApiErrorCopy | null>(null);

  const trimmedTitle = title.trim();
  const trimmedText = text.trim();
  const trimmedSource = source_url.trim();
  const titleError = touched && !trimmedTitle ? '请填写论文标题。' : null;
  const textError = touched && !trimmedText ? '请粘贴论文正文。' : null;
  const sourceError =
    touched && trimmedSource && !isHttpUrl(trimmedSource)
      ? '来源链接需要以 http:// 或 https:// 开头。'
      : null;

  useEffect(() => {
    onPendingChange(pending);
  }, [onPendingChange, pending]);

  useEffect(() => {
    const element = textRef.current;
    if (!element) return;
    element.style.height = 'auto';
    element.style.height = `${Math.min(element.scrollHeight, 320)}px`;
  }, [text]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setTouched(true);
    setErrorCopy(null);
    if (!trimmedTitle || !trimmedText || sourceError || pending) {
      if (!trimmedTitle) titleRef.current?.focus();
      return;
    }

    setPending(true);
    try {
      const paper = await services.papers
        .createFromText(box_id, {
          title: trimmedTitle,
          text: trimmedText,
          source_url: trimmedSource || undefined,
        })
        .then(unwrap);
      onImported(paper, 'text');
    } catch (cause) {
      setErrorCopy(getApiErrorCopy(cause));
    } finally {
      setPending(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-5">
        <div>
          <div className="flex items-baseline justify-between gap-3">
            <label htmlFor="import-text-title" className="text-sm font-medium text-ink">
              标题 <span className="text-error">*</span>
            </label>
            <span className="text-xs text-ink-muted nums">
              {title.length}/{TITLE_MAX}
            </span>
          </div>
          <input
            ref={titleRef}
            id="import-text-title"
            value={title}
            maxLength={TITLE_MAX}
            autoComplete="off"
            placeholder="例如：添加剂工程提升钙钛矿电池的湿热稳定性"
            aria-invalid={Boolean(titleError)}
            className={cn(
              FIELD_CLASS,
              'mt-2 h-10',
              titleError && 'border-error focus:border-error focus:ring-error',
            )}
            onChange={(event) => {
              setTitle(event.target.value);
              if (!touched) setTouched(true);
            }}
            onBlur={() => setTouched(true)}
          />
          {titleError ? (
            <p role="alert" className="mt-1.5 text-xs text-error">
              {titleError}
            </p>
          ) : null}
        </div>

        <div>
          <label htmlFor="import-text-source" className="text-sm font-medium text-ink">
            来源链接 <span className="text-ink-muted">（可选）</span>
          </label>
          <input
            id="import-text-source"
            type="url"
            value={source_url}
            maxLength={SOURCE_MAX}
            autoComplete="off"
            placeholder="https://doi.org/…"
            aria-invalid={Boolean(sourceError)}
            className={cn(
              FIELD_CLASS,
              'mt-2 h-10',
              sourceError && 'border-error focus:border-error focus:ring-error',
            )}
            onChange={(event) => setSourceUrl(event.target.value)}
            onBlur={() => setTouched(true)}
          />
          {sourceError ? (
            <p role="alert" className="mt-1.5 text-xs text-error">
              {sourceError}
            </p>
          ) : null}
        </div>

        <div>
          <div className="flex items-baseline justify-between gap-3">
            <label htmlFor="import-text-body" className="text-sm font-medium text-ink">
              正文 <span className="text-error">*</span>
            </label>
            <span className="text-xs text-ink-muted nums">{text.length} 字</span>
          </div>
          <textarea
            ref={textRef}
            id="import-text-body"
            value={text}
            rows={8}
            placeholder="从 PDF 或网页复制正文，段落之间用空行分隔。"
            aria-invalid={Boolean(textError)}
            className={cn(
              FIELD_CLASS,
              'mt-2 min-h-[180px] max-h-[320px] resize-none overflow-y-auto py-2 leading-relaxed',
              textError && 'border-error focus:border-error focus:ring-error',
            )}
            onChange={(event) => setText(event.target.value)}
            onBlur={() => setTouched(true)}
          />
          {textError ? (
            <p role="alert" className="mt-1.5 text-xs text-error">
              {textError}
            </p>
          ) : (
            <p className="mt-1.5 text-xs leading-relaxed text-ink-muted">
              系统按空行分段并自动解析；建议至少粘贴摘要与方法段落。
            </p>
          )}
        </div>

        {errorCopy ? <ImportErrorNotice copy={errorCopy} /> : null}
      </div>

      <footer className="flex items-center justify-end gap-2 border-t border-border px-5 py-4">
        <Button type="button" variant="secondary" disabled={pending} onClick={onCancel}>
          取消
        </Button>
        <Button type="submit" loading={pending}>
          导入并解析
        </Button>
      </footer>
    </form>
  );
}