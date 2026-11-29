import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { AnimatePresence, motion } from 'framer-motion';
import {
  ExternalLink,
  FileText,
  KeyRound,
  Loader2,
  PanelRightClose,
  PanelRightOpen,
  SendHorizontal,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { QARecord } from '@/contracts/domain';
import { services } from '@/services';
import { ApiCallError, errorMessage, unwrap } from '@/lib/errors';
import { getApiErrorCopy } from '@/lib/api-error-copy';
import { getErrorMessage } from '@/lib/copy/error-codes';
import { useWorkspace } from '@/stores/workspace';
import { useIsWide } from '@/hooks/use-media-query';
import { usePublicDemo } from '@/hooks/use-public-demo';
import { clearLlmApiKey, getLlmApiKey, saveLlmApiKey } from '@/lib/llm-settings';
import { useFocusTrap } from '@/hooks/use-focus-trap';
import { EASE_STANDARD, DURATION } from '@/lib/motion';
import { cn } from '@/lib/utils';
import { Tooltip } from '@/components/ui/tooltip';
import { Button } from '@/components/ui/button';
import { ErrorState } from '@/components/ui/error-state';
import { Skeleton } from '@/components/ui/skeleton';
import { StatusBadge, type StatusKind } from '@/components/ui/status-badge';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { EvidenceLink } from '@/components/common/evidence-link';

const STATUS: Record<string, { kind: StatusKind; label: string }> = {
  queued: { kind: 'pending', label: '排队中' },
  processing: { kind: 'pending', label: '生成中' },
  completed: { kind: 'success', label: '已完成' },
  partial: { kind: 'warn', label: '部分完成' },
  failed: { kind: 'error', label: '失败' },
};

const PLACEHOLDER_MARKERS = ['占位', 'dev_extractive', '抽取式', '未经模型归纳'];

const SUGGESTIONS = [
  '25 摄氏度下去除率是多少？',
  '这篇论文的实验条件有哪些？',
  '总结盒内论文关于吸附量的结论。',
];

function isPlaceholder(record: QARecord): boolean {
  return (record.warnings ?? []).some((warning) =>
    PLACEHOLDER_MARKERS.some((marker) => warning.includes(marker)),
  );
}

function AgentContextChip() {
  const context = useWorkspace((state) => state.agentContext);
  const clear = useWorkspace((state) => state.clearAgentContext);
  if (!context) return null;

  return (
    <div className="border-b border-border bg-bg px-3 py-2.5">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <p className="lab-kicker">当前上下文</p>
          <p className="mt-1 truncate font-serif text-base text-ink" title={context.paper_title}>
            {context.paper_title}
          </p>
          <p className="lab-mono mt-1 text-[10px] uppercase tracking-[0.1em] text-ink-muted">
            第 {context.page_number ?? '—'} 页
            {context.paragraph_index !== null ? ` / 第 ${context.paragraph_index + 1} 段` : ''}
          </p>
          {context.excerpt ? (
            <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-ink-secondary">
              “{context.excerpt}”
            </p>
          ) : null}
        </div>
        <button
          type="button"
          onClick={clear}
          aria-label="清除上下文"
          className="mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-sm text-ink-muted transition-colors duration-fast ease-standard hover:bg-surface hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
        >
          <X className="h-3 w-3" aria-hidden />
        </button>
      </div>
    </div>
  );
}

function CitationList({ record }: { record: QARecord }) {
  if (record.citations.length === 0) return null;
  return (
    <div className="mt-3 space-y-2 border-t border-border pt-3">
      <p className="lab-mono text-[9px] uppercase tracking-[0.12em] text-ink-muted">
        引用 · {record.citations.length}
      </p>
      {record.citations.map((citation, index) => {
        const ref = citation.source_ref;
        if (ref?.source_type === 'paper_metadata') {
          const paperUrl =
            ref.url && ref.url.startsWith('/') ? ref.url : null;
          return (
            <div
              key={`${citation.evidence_id}-${index}`}
              className="border border-border bg-bg px-3 py-2 text-xs leading-relaxed text-ink-secondary"
            >
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className="lab-mono text-[9px] uppercase tracking-[0.08em] text-ink-muted">
                  论文题录
                </span>
                {paperUrl ? (
                  <Link
                    to={paperUrl}
                    className="inline-flex min-w-0 items-center gap-1 text-[11px] text-accent hover:text-accent-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
                  >
                    <span className="truncate">{ref.label || '打开论文'}</span>
                    <FileText className="h-3 w-3 shrink-0" aria-hidden />
                  </Link>
                ) : (
                  <span className="text-[11px] text-ink-muted">{ref.label || '论文题录'}</span>
                )}
              </div>
              <p className="mt-1 line-clamp-3">{citation.quote}</p>
            </div>
          );
        }
        if (ref?.source_type === 'web_result') {
          const webUrl =
            ref.url && /^https?:\/\//i.test(ref.url) ? ref.url : null;
          return (
            <div
              key={`${citation.evidence_id}-${index}`}
              className="border border-border bg-bg px-3 py-2 text-xs leading-relaxed text-ink-secondary"
            >
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className="lab-mono text-[9px] uppercase tracking-[0.08em] text-ink-muted">
                  网络检索
                </span>
                {webUrl ? (
                  <a
                    href={webUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex min-w-0 items-center gap-1 text-[11px] text-accent hover:text-accent-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
                  >
                    <span className="truncate">{ref.label || ref.locator || webUrl}</span>
                    <ExternalLink className="h-3 w-3 shrink-0" aria-hidden />
                  </a>
                ) : (
                  <span className="text-[11px] text-ink-muted">{ref.label || '网页来源'}</span>
                )}
              </div>
              <p className="mt-1 line-clamp-3">{citation.quote}</p>
            </div>
          );
        }
        return citation.paper_id ? (
          <EvidenceLink
            key={`${citation.evidence_id}-${index}`}
            evidence_id={citation.evidence_id}
            fallback_quote={citation.quote}
            variant="citation"
            label={citation.paper_id}
          />
        ) : (
          <div
            key={`${citation.evidence_id}-${index}`}
            className="border border-border bg-bg px-3 py-2 text-xs leading-relaxed text-ink-secondary"
          >
            <p className="lab-mono text-[9px] uppercase tracking-[0.08em] text-ink-muted">
              盒内记录
            </p>
            <p className="mt-1 line-clamp-3">{citation.quote}</p>
          </div>
        );
      })}
    </div>
  );
}

function Message({ record }: { record: QARecord }) {
  const status = STATUS[record.processing_status] ?? STATUS.queued;
  const placeholder = isPlaceholder(record);
  return (
    <article className="border-b border-border px-3 py-4 last:border-b-0">
      <div className="flex items-start justify-between gap-2">
        <p className="text-xs font-medium leading-5 text-ink">{record.question}</p>
        <div className="flex shrink-0 items-center gap-1.5">
          {!placeholder && record.client_kind ? (
            <span className="lab-mono border border-border px-1.5 py-0.5 text-[8px] uppercase tracking-[0.08em] text-ink-muted">
              {record.client_kind}
            </span>
          ) : null}
          <StatusBadge status={status.kind}>{status.label}</StatusBadge>
        </div>
      </div>

      {record.answer ? (
        <p className="mt-3 whitespace-pre-wrap border-l border-accent pl-3 text-[13px] leading-7 text-ink-secondary">
          {record.answer}
        </p>
      ) : record.processing_status === 'failed' ? (
        <p className="mt-3 text-xs leading-relaxed text-error">
          {getErrorMessage(record.error?.code, record.error?.message ?? '这次回答没有生成。')}
        </p>
      ) : (
        <p className="mt-3 text-xs text-ink-muted">正在整理盒内依据…</p>
      )}

      {placeholder ? (
        <p className="mt-3 border border-warn bg-surface px-2.5 py-1.5 text-[10px] leading-5 text-ink-secondary">
          <span className="lab-mono mr-1 text-[9px] uppercase tracking-[0.08em] text-warn">
            占位结果
          </span>
          当前由本地抽取式客户端生成，内容为原文句子，未经过真实模型归纳。
        </p>
      ) : null}

      {record.warnings && record.warnings.length > 0 ? (
        <ul className="mt-2 space-y-1 text-[10px] leading-5 text-ink-muted">
          {record.warnings.map((warning) => (
            <li key={warning}>· {warning}</li>
          ))}
        </ul>
      ) : null}

      <CitationList record={record} />
    </article>
  );
}

function AgentBody({ box_id }: { box_id: string }) {
  const queryClient = useQueryClient();
  const agentContext = useWorkspace((state) => state.agentContext);
  const [question, setQuestion] = useState('');
  const [clearOpen, setClearOpen] = useState(false);
  const [apiKey, setApiKey] = useState(() => getLlmApiKey());
  const [keyOpen, setKeyOpen] = useState(false);
  const [keyDraft, setKeyDraft] = useState('');
  const [keyError, setKeyError] = useState<string | null>(null);
  const publicDemo = usePublicDemo();
  const bottomRef = useRef<HTMLDivElement>(null);

  const history = useQuery({
    queryKey: ['qa', box_id],
    queryFn: ({ signal }) => services.qa.listMessages(box_id, { signal }).then(unwrap),
    enabled: Boolean(box_id),
  });

  const mutation = useMutation({
    mutationFn: (text: string) =>
      services.qa
        .ask(box_id, {
          question: text,
          answer_type: 'box_qa',
          context: agentContext
            ? {
                paper_id: agentContext.paper_id,
                paper_title: agentContext.paper_title,
                page_number: agentContext.page_number,
                paragraph_index: agentContext.paragraph_index,
                excerpt: agentContext.excerpt,
              }
            : undefined,
        })
        .then(unwrap),
    onSuccess: (record) => {
      queryClient.setQueryData<QARecord[]>(['qa', box_id], (previous) => [
        ...(previous ?? []),
        record,
      ]);
      setQuestion('');
      void queryClient.invalidateQueries({ queryKey: ['qa', box_id] });
    },
    onError: (error) => {
      if (error instanceof ApiCallError && error.code === 'LLM_API_KEY_REQUIRED') {
        setKeyOpen(true);
      }
      // 后端会把失败记录落库；刷新历史才能看到 failed 状态与错误码。
      void queryClient.invalidateQueries({ queryKey: ['qa', box_id] });
    },
  });

  const clearMutation = useMutation({
    mutationFn: () => services.qa.clearMessages(box_id).then(unwrap),
    onSuccess: () => {
      queryClient.setQueryData<QARecord[]>(['qa', box_id], []);
      void queryClient.invalidateQueries({ queryKey: ['qa', box_id] });
    },
  });

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: 'end' });
  }, [history.data, mutation.isPending]);

  function submit(text: string) {
    const trimmed = text.trim();
    if (!trimmed || mutation.isPending) return;
    if (!getLlmApiKey()) {
      setQuestion(trimmed);
      setKeyDraft('');
      setKeyError(null);
      setKeyOpen(true);
      return;
    }
    mutation.mutate(trimmed);
  }

  function openKeyDialog() {
    setKeyDraft('');
    setKeyError(null);
    setKeyOpen(true);
  }

  function saveKey(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = keyDraft.trim();
    if (!value) {
      setKeyError('请填写 API Key。');
      return;
    }
    saveLlmApiKey(value);
    setApiKey(value);
    setKeyOpen(false);
    setKeyDraft('');
    setKeyError(null);
  }

  function removeKey() {
    clearLlmApiKey();
    setApiKey('');
    setKeyOpen(false);
  }

  const failure = mutation.error ? getApiErrorCopy(mutation.error) : null;

  return (
    <>
      {!apiKey ? (
        <div className="border-b border-border bg-warn-soft px-3 py-2.5">
          <p className="text-[11px] leading-5 text-ink-secondary">
            Agent 需要 LLM API Key。未提交 Key 前不会调用模型，也不会生成回答。
          </p>
          <Button className="mt-2" size="sm" variant="secondary" onClick={openKeyDialog}>
            <KeyRound className="h-3 w-3" aria-hidden />
            配置 API Key
          </Button>
        </div>
      ) : null}
      <div className="min-h-0 flex-1 overflow-y-auto">
        {(history.data?.length ?? 0) > 0 ? (
          <div className="flex items-center justify-between border-b border-border px-3 py-1.5">
            <span className="lab-mono text-[9px] uppercase tracking-[0.1em] text-ink-muted">
              历史 · {history.data?.length ?? 0}
            </span>
            {publicDemo ? null : (
              <button
                type="button"
                onClick={() => setClearOpen(true)}
                className="inline-flex items-center gap-1 rounded-sm px-1.5 py-1 text-[10px] text-ink-muted transition-colors duration-fast ease-standard hover:bg-surface hover:text-error focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
              >
                <Trash2 className="h-3 w-3" aria-hidden />
                清空对话
              </button>
            )}
          </div>
        ) : null}
        {history.isPending ? (
          <div className="space-y-3 p-3" role="status" aria-label="问答历史加载中">
            <Skeleton variant="paragraph" />
            <Skeleton variant="paragraph" />
          </div>
        ) : history.error ? (
          <div className="p-3">
            <ErrorState
              variant="card"
              title="问答历史加载失败"
              reason={errorMessage(history.error)}
              hint="检查后端是否在线后重试；历史记录不会丢失。"
              code={history.error instanceof ApiCallError ? history.error.code : undefined}
              onRetry={() => void history.refetch()}
              retrying={history.isFetching}
            />
          </div>
        ) : (history.data?.length ?? 0) === 0 && !mutation.isPending ? (
          <div className="p-4">
            <p className="lab-kicker">Evidence Q&amp;A</p>
            <h2 className="mt-2 font-serif text-xl leading-tight text-ink">
              先有证据，
              <br />
              再回答问题。
            </h2>
            <p className="mt-2 text-xs leading-6 text-ink-secondary">
              回答只使用当前盒子里的论文片段与笔记；没有依据时会明确说明，并保留引用位置。
            </p>
            <p className="mt-1 text-[10px] leading-5 text-ink-muted">
              回答只依据盒内资料；若后端使用占位客户端，结果会标注「占位结果」。
            </p>
            <div className="mt-4 space-y-2">
              {SUGGESTIONS.map((item) => (
                <button
                  key={item}
                  type="button"
                  onClick={() => submit(item)}
                  className="block w-full border border-border bg-surface px-3 py-2 text-left text-xs leading-5 text-ink-secondary transition-colors duration-fast ease-standard hover:border-ink-muted hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
                >
                  {item}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div>
            {(history.data ?? []).map((record) => (
              <Message key={record.id} record={record} />
            ))}
            {mutation.isPending ? (
              <div className="border-b border-border px-3 py-4" role="status">
                <p className="text-xs font-medium text-ink">
                  {question.trim() || mutation.variables || '正在提问…'}
                </p>
                <p className="mt-2 inline-flex items-center gap-1.5 text-xs text-ink-muted">
                  <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
                  正在盒内检索依据并生成回答…
                </p>
              </div>
            ) : null}
            <div ref={bottomRef} />
          </div>
        )}
      </div>

      {failure ? (
        <div className="border-t border-border p-3">
          <ErrorState
            variant="inline"
            title={failure.title}
            reason={failure.reason}
            hint={failure.hint}
            code={mutation.error instanceof ApiCallError ? mutation.error.code : undefined}
            onRetry={
              mutation.variables ? () => submit(String(mutation.variables)) : undefined
            }
            retrying={mutation.isPending}
          />
        </div>
      ) : null}

      <div className="border-t border-border p-3">
        <form
          onSubmit={(event) => {
            event.preventDefault();
            submit(question);
          }}
        >
          <textarea
            value={question}
            rows={2}
            disabled={mutation.isPending || !box_id}
            placeholder="向 Agent 提问，例如：25 摄氏度下的去除率是多少？"
            aria-label="向 Agent 提问"
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey) {
                event.preventDefault();
                submit(question);
              }
            }}
            className="w-full resize-none rounded-sm border border-border bg-surface px-3 py-2 text-xs leading-5 text-ink placeholder:text-ink-muted transition-colors duration-fast ease-standard hover:border-ink-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent-ring disabled:opacity-60"
          />
          <div className="mt-2 flex items-center justify-between gap-2">
            <span className="text-[9px] leading-4 text-ink-muted">
              回答可能不完整；请以引用原文为准。
            </span>
            <button
              type="button"
              onClick={openKeyDialog}
              className="shrink-0 rounded-sm px-1 text-[9px] text-ink-muted underline-offset-2 hover:text-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
            >
              {apiKey ? 'API Key 已配置' : 'API Key'}
            </button>
            <Button
              type="submit"
              size="sm"
              loading={mutation.isPending}
              disabled={!question.trim() || mutation.isPending}
            >
              <SendHorizontal className="h-3.5 w-3.5" aria-hidden />
              提问
            </Button>
          </div>
        </form>
      </div>

      <ConfirmDialog
        open={clearOpen}
        onOpenChange={setClearOpen}
        title="清空问答历史？"
        description="会删除当前盒子的全部问答记录；论文、证据和分析结果不受影响。"
        confirmLabel="清空"
        destructive
        onConfirm={async () => {
          await clearMutation.mutateAsync();
        }}
      />
      {keyOpen ? (
        <div
          className="fixed inset-0 z-[90] flex items-center justify-center bg-overlay/60 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="配置 LLM API Key"
        >
          <form
            onSubmit={saveKey}
            className="w-full max-w-sm rounded-lg border border-border bg-surface p-5 shadow-md"
          >
            <div className="flex items-center gap-2">
              <KeyRound className="h-4 w-4 text-accent" aria-hidden />
              <h2 className="font-serif text-xl text-ink">配置 LLM API Key</h2>
            </div>
            <p className="mt-2 text-xs leading-6 text-ink-secondary">
              Agent 使用你的 DeepSeek API Key 生成回答。Key 只保存在当前浏览器会话，不写入后端数据库；每次问答随请求头发送给后端，仅用于本次模型调用。
            </p>
            <label htmlFor="llm-api-key" className="mt-4 block text-xs font-medium text-ink">
              API Key
            </label>
            <input
              id="llm-api-key"
              type="password"
              autoComplete="off"
              autoFocus
              value={keyDraft}
              onChange={(event) => setKeyDraft(event.target.value)}
              placeholder="sk-..."
              className="mt-1 h-10 w-full rounded-sm border border-border bg-bg px-3 text-sm text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent-ring"
            />
            {keyError ? (
              <p role="alert" className="mt-1.5 text-xs text-error">{keyError}</p>
            ) : null}
            <div className="mt-4 flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={removeKey}
                className="text-xs text-ink-muted hover:text-error"
              >
                清除已保存 Key
              </button>
              <div className="flex gap-2">
                <Button type="button" variant="secondary" size="sm" onClick={() => setKeyOpen(false)}>
                  取消
                </Button>
                <Button type="submit" size="sm">保存</Button>
              </div>
            </div>
          </form>
        </div>
      ) : null}
    </>
  );
}

function AgentContent({ onCollapse }: { onCollapse?: () => void }) {
  const box_id = useWorkspace((state) => state.activeBoxId);
  return (
    <div className="flex h-full flex-col">
      <div className="flex h-11 shrink-0 items-center gap-2 border-b border-border px-3">
        <Sparkles className="h-3.5 w-3.5 text-ink-muted" aria-hidden />
        <span className="lab-kicker text-ink-secondary">Agent</span>
        <span className="lab-mono ml-1 border border-border px-1.5 py-0.5 text-[8px] uppercase tracking-[0.1em] text-ink-muted">
          Evidence
        </span>
        {onCollapse ? (
          <Tooltip label="收起 Agent" side="top">
            <button
              type="button"
              onClick={onCollapse}
              aria-label="收起 Agent"
              className="ml-auto inline-flex h-7 w-7 items-center justify-center rounded-sm text-ink-secondary transition-colors duration-fast ease-standard hover:bg-surface hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
            >
              <PanelRightClose className="h-4 w-4" aria-hidden />
            </button>
          </Tooltip>
        ) : null}
      </div>
      <AgentContextChip />
      {box_id ? (
        <AgentBody box_id={box_id} />
      ) : (
        <div className="flex flex-1 items-center justify-center px-4 text-xs text-ink-muted">
          进入课题盒子后即可提问。
        </div>
      )}
    </div>
  );
}

export function AgentPanel() {
  const open = useWorkspace((state) => state.agentOpen);
  const setOpen = useWorkspace((state) => state.setAgentOpen);
  const drawerOpen = useWorkspace((state) => state.agentDrawerOpen);
  const setDrawerOpen = useWorkspace((state) => state.setAgentDrawerOpen);
  const isWide = useIsWide();
  const drawerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (isWide) setDrawerOpen(false);
  }, [isWide, setDrawerOpen]);

  useFocusTrap(drawerOpen && !isWide, drawerRef, () => setDrawerOpen(false));

  return (
    <>
      <motion.aside
        initial={false}
        animate={{ width: open ? 380 : 48 }}
        transition={{ duration: DURATION.base, ease: EASE_STANDARD }}
        className="hidden h-full shrink-0 overflow-hidden border-l border-border bg-bg xl:block"
      >
        {open ? (
          <AgentContent onCollapse={() => setOpen(false)} />
        ) : (
          <div className="flex h-full flex-col items-center">
            <div className="flex h-10 w-full items-center justify-center border-b border-border">
              <Tooltip label="展开 Agent" side="top">
                <button
                  type="button"
                  onClick={() => setOpen(true)}
                  aria-label="展开 Agent"
                  className="inline-flex h-7 w-7 items-center justify-center rounded-sm text-ink-secondary transition-colors duration-fast ease-standard hover:bg-surface hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
                >
                  <PanelRightOpen className="h-4 w-4" aria-hidden />
                </button>
              </Tooltip>
            </div>
            <button
              type="button"
              onClick={() => setOpen(true)}
              aria-label="展开 Agent"
              className="flex flex-1 items-center justify-center focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent-ring"
            >
              <span className="text-[11px] font-medium uppercase tracking-[0.24em] text-ink-muted [writing-mode:vertical-rl]">
                Agent
              </span>
            </button>
            <div className="pb-3">
              <Sparkles className="h-3.5 w-3.5 text-ink-muted" aria-hidden />
            </div>
          </div>
        )}
      </motion.aside>

      <AnimatePresence>
        {drawerOpen && !isWide ? (
          <motion.div
            key="agent-drawer"
            className="absolute inset-0 z-40 xl:hidden"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: DURATION.fast }}
          >
            <div
              className="absolute inset-0 bg-overlay"
              onClick={() => setDrawerOpen(false)}
              aria-hidden
            />
            <motion.div
              ref={drawerRef}
              role="dialog"
              aria-modal="true"
              aria-label="Agent 面板"
              tabIndex={-1}
              initial={{ x: '100%' }}
              animate={{ x: 0 }}
              exit={{ x: '100%' }}
              transition={{ duration: DURATION.base, ease: EASE_STANDARD }}
              className={cn(
                'absolute inset-y-0 right-0 flex w-[380px] max-w-[92vw] flex-col',
                'border-l border-border bg-bg shadow-md',
              )}
            >
              <AgentContent onCollapse={() => setDrawerOpen(false)} />
            </motion.div>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </>
  );
}
