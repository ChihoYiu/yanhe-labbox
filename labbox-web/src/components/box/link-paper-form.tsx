import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ArrowLeft, Link2 } from 'lucide-react';
import { services } from '@/services';
import { ApiCallError, unwrap } from '@/lib/errors';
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

function parseAuthors(value: string): string[] {
  return value
    .split(/[,，;；]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

export function LinkPaperForm({
  box_id,
  onPendingChange,
  onImported,
  onCancel,
}: PaperImportFormProps) {
  const urlRef = useRef<HTMLInputElement>(null);
  const titleRef = useRef<HTMLInputElement>(null);
  const [phase, setPhase] = useState<'input' | 'review'>('input');
  const [url, setUrl] = useState('');
  const [resolvedUrl, setResolvedUrl] = useState('');
  const [resolvedAuthors, setResolvedAuthors] = useState<string[]>([]);
  const [title, setTitle] = useState('');
  const [authorText, setAuthorText] = useState('');
  const [yearText, setYearText] = useState('');
  const [urlTouched, setUrlTouched] = useState(false);
  const [reviewTouched, setReviewTouched] = useState(false);
  const [resolving, setResolving] = useState(false);
  const [pending, setPending] = useState(false);
  const [resolveError, setResolveError] = useState<ApiErrorCopy | null>(null);
  const [manualNotice, setManualNotice] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<ApiErrorCopy | null>(null);

  const busy = resolving || pending;
  const trimmedUrl = url.trim();
  const urlError =
    urlTouched && trimmedUrl && !isHttpUrl(trimmedUrl)
      ? '链接需要以 http:// 或 https:// 开头。'
      : null;

  const trimmedTitle = title.trim();
  const year = Number(yearText);
  const currentYear = new Date().getFullYear();
  const titleError = reviewTouched && !trimmedTitle ? '请填写论文标题。' : null;
  const yearError =
    reviewTouched && yearText.trim() && (!Number.isInteger(year) || year < 1900 || year > currentYear + 1)
      ? `年份需要在 1900–${currentYear + 1} 之间。`
      : null;

  useEffect(() => {
    onPendingChange(busy);
  }, [busy, onPendingChange]);

  useEffect(() => {
    if (phase === 'review') titleRef.current?.focus();
  }, [phase]);

  async function resolveUrl() {
    setUrlTouched(true);
    setResolveError(null);
    setManualNotice(null);
    if (!trimmedUrl || !isHttpUrl(trimmedUrl) || busy) {
      urlRef.current?.focus();
      return;
    }

    setResolving(true);
    try {
      const result = await services.papers.resolveLink({ url: trimmedUrl }).then(unwrap);
      setResolvedUrl(trimmedUrl);
      setResolvedAuthors(result.authors);
      setTitle(result.title);
      setAuthorText(result.authors.join('，'));
      setYearText(String(result.year));
      setReviewTouched(false);
      setPhase('review');
    } catch (cause) {
      if (cause instanceof ApiCallError && cause.code === 'NOT_FOUND') {
        setResolvedUrl(trimmedUrl);
        setResolvedAuthors([]);
        setTitle('');
        setAuthorText('');
        setYearText('');
        setReviewTouched(false);
        setManualNotice(
          '没有从该链接识别到题录信息。可以手动填写标题与作者，先完成登记；正文可之后再补。',
        );
        setPhase('review');
      } else {
        setResolveError(getApiErrorCopy(cause));
      }
    } finally {
      setResolving(false);
    }
  }

  async function handleResolve(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await resolveUrl();
  }

  async function handleConfirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setReviewTouched(true);
    setSubmitError(null);
    if (!trimmedTitle || yearError || busy) {
      if (!trimmedTitle) titleRef.current?.focus();
      return;
    }

    setPending(true);
    try {
      const paper = await services.papers
        .createFromLink(box_id, {
          url: resolvedUrl,
          title: trimmedTitle,
          authors:
            authorText.trim() === resolvedAuthors.join('，')
              ? resolvedAuthors
              : parseAuthors(authorText),
          year: Number.isInteger(year) && year > 0 ? year : currentYear,
        })
        .then(unwrap);
      onImported(paper, 'link');
    } catch (cause) {
      setSubmitError(getApiErrorCopy(cause));
    } finally {
      setPending(false);
    }
  }

  if (phase === 'input') {
    return (
      <form onSubmit={handleResolve} noValidate className="flex min-h-0 flex-1 flex-col">
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-5">
          <div>
            <label htmlFor="import-link-url" className="text-sm font-medium text-ink">
              论文链接 <span className="text-error">*</span>
            </label>
            <div className="relative mt-2">
              <Link2
                className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted"
                aria-hidden
              />
              <input
                ref={urlRef}
                id="import-link-url"
                type="url"
                value={url}
                maxLength={SOURCE_MAX}
                autoComplete="off"
                placeholder="https://doi.org/… 或 https://arxiv.org/abs/…"
                aria-invalid={Boolean(urlError)}
                className={cn(
                  FIELD_CLASS,
                  'h-10 pl-9',
                  urlError && 'border-error focus:border-error focus:ring-error',
                )}
                onChange={(event) => {
                  setUrl(event.target.value);
                  if (!urlTouched) setUrlTouched(true);
                }}
                onBlur={() => setUrlTouched(true)}
              />
            </div>
            {urlError ? (
              <p role="alert" className="mt-1.5 text-xs text-error">
                {urlError}
              </p>
            ) : (
              <p className="mt-1.5 text-xs leading-relaxed text-ink-muted">
                先解析题录信息，确认标题、作者与年份后再登记入库。
              </p>
            )}
          </div>

          {resolving ? (
            <p role="status" className="text-xs text-ink-secondary">
              正在解析链接中的题录信息…
            </p>
          ) : null}

          {resolveError ? (
            <ImportErrorNotice
              copy={resolveError}
              onRetry={() => void resolveUrl()}
              retryLabel="重新解析"
            />
          ) : null}
        </div>

        <footer className="flex items-center justify-end gap-2 border-t border-border px-5 py-4">
          <Button type="button" variant="secondary" disabled={busy} onClick={onCancel}>
            取消
          </Button>
          <Button type="submit" loading={resolving}>
            解析链接
          </Button>
        </footer>
      </form>
    );
  }

  return (
    <form onSubmit={handleConfirm} noValidate className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-5">
        <button
          type="button"
          disabled={pending}
          onClick={() => {
            setPhase('input');
            setSubmitError(null);
          }}
          className="inline-flex items-center gap-1.5 rounded-sm text-xs text-ink-secondary transition-colors duration-fast ease-standard hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring focus-visible:ring-offset-2 focus-visible:ring-offset-surface disabled:pointer-events-none disabled:opacity-50"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden />
          重新填写链接
        </button>

        <div className="rounded-md border border-border bg-bg px-3 py-2">
          <p className="text-[11px] font-medium uppercase tracking-[0.14em] text-ink-muted">
            来源
          </p>
          <p className="mt-0.5 break-all text-xs text-ink-secondary">{resolvedUrl}</p>
        </div>

        {manualNotice ? (
          <p role="status" className="text-xs leading-relaxed text-ink-secondary">
            {manualNotice}
          </p>
        ) : (
          <p className="text-xs leading-relaxed text-ink-muted">
            请核对解析结果；标题为必填，作者用逗号分隔。
          </p>
        )}

        <div>
          <div className="flex items-baseline justify-between gap-3">
            <label htmlFor="import-link-title" className="text-sm font-medium text-ink">
              标题 <span className="text-error">*</span>
            </label>
            <span className="text-xs text-ink-muted nums">
              {title.length}/{TITLE_MAX}
            </span>
          </div>
          <input
            ref={titleRef}
            id="import-link-title"
            value={title}
            maxLength={TITLE_MAX}
            autoComplete="off"
            placeholder="填写论文标题"
            aria-invalid={Boolean(titleError)}
            className={cn(
              FIELD_CLASS,
              'mt-2 h-10',
              titleError && 'border-error focus:border-error focus:ring-error',
            )}
            onChange={(event) => {
              setTitle(event.target.value);
              setReviewTouched(true);
            }}
            onBlur={() => setReviewTouched(true)}
          />
          {titleError ? (
            <p role="alert" className="mt-1.5 text-xs text-error">
              {titleError}
            </p>
          ) : null}
        </div>

        <div className="grid gap-4 sm:grid-cols-[1fr_120px]">
          <div>
            <label htmlFor="import-link-authors" className="text-sm font-medium text-ink">
              作者 <span className="text-ink-muted">（可选）</span>
            </label>
            <input
              id="import-link-authors"
              value={authorText}
              autoComplete="off"
              placeholder="Zhao Lin，Chen Wei"
              className={cn(FIELD_CLASS, 'mt-2 h-10')}
              onChange={(event) => setAuthorText(event.target.value)}
            />
          </div>
          <div>
            <label htmlFor="import-link-year" className="text-sm font-medium text-ink">
              年份
            </label>
            <input
              id="import-link-year"
              inputMode="numeric"
              value={yearText}
              autoComplete="off"
              placeholder="2024"
              aria-invalid={Boolean(yearError)}
              className={cn(
                FIELD_CLASS,
                'mt-2 h-10 nums',
                yearError && 'border-error focus:border-error focus:ring-error',
              )}
              onChange={(event) => {
                setYearText(event.target.value);
                setReviewTouched(true);
              }}
              onBlur={() => setReviewTouched(true)}
            />
            {yearError ? (
              <p role="alert" className="mt-1.5 text-xs text-error">
                {yearError}
              </p>
            ) : null}
          </div>
        </div>

        {submitError ? <ImportErrorNotice copy={submitError} /> : null}
      </div>

      <footer className="flex items-center justify-end gap-2 border-t border-border px-5 py-4">
        <Button type="button" variant="secondary" disabled={pending} onClick={onCancel}>
          取消
        </Button>
        <Button type="submit" loading={pending}>
          确认登记
        </Button>
      </footer>
    </form>
  );
}