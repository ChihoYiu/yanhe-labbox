import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, GitCompareArrows, Loader2 } from 'lucide-react';
import type { AnalysisResult } from '@/contracts/domain';
import { services } from '@/services';
import { ApiCallError, errorMessage, unwrap } from '@/lib/errors';
import { getApiErrorCopy } from '@/lib/api-error-copy';
import {
  adaptComparabilityChecks,
  pendingConfirmationDimensions,
} from '@/lib/adapters/comparability';
import { Button } from '@/components/ui/button';
import { ErrorState } from '@/components/ui/error-state';
import { Skeleton } from '@/components/ui/skeleton';
import { StatusBadge } from '@/components/ui/status-badge';
import { toast } from '@/components/ui/toast';
import { ComparabilityReport } from '@/components/analysis/comparability-report';
import { useWorkspaceContext } from './workspace-context';
import { WorkspacePage } from './page-shell';

export function ComparabilityPage() {
  const { box_id, dataset_id } = useParams();
  const [search] = useSearchParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { papers, datasets } = useWorkspaceContext();

  const dataset = datasets?.find((item) => item.id === dataset_id);
  const usablePapers = useMemo(
    () =>
      (papers ?? []).filter(
        (paper) =>
          paper.processing_status === 'completed' || paper.processing_status === 'partial',
      ),
    [papers],
  );

  const [paperIds, setPaperIds] = useState<string[]>([]);
  const [analysis, setAnalysis] = useState<AnalysisResult | null>(null);
  const [running, setRunning] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const started = useRef(false);

  useEffect(() => {
    if (paperIds.length > 0) return;
    const fromQuery = search.get('paper_id');
    if (fromQuery && usablePapers.some((paper) => paper.id === fromQuery)) {
      setPaperIds([fromQuery]);
      return;
    }
    if (usablePapers.length > 0) {
      setPaperIds(usablePapers.map((paper) => paper.id));
    }
  }, [paperIds.length, search, usablePapers]);

  const runCheck = useCallback(async () => {
    if (!box_id || !dataset_id || paperIds.length === 0) return;
    setRunning(true);
    setError(null);
    try {
      const result = await services.analyses
        .create({
          box_id,
          analysis_type: 'comparability_check',
          dataset_id,
          paper_ids: paperIds,
        })
        .then(unwrap);
      setAnalysis(result);
    } catch (cause) {
      setError(cause);
    } finally {
      setRunning(false);
    }
  }, [box_id, dataset_id, paperIds]);

  useEffect(() => {
    if (started.current) return;
    if (!dataset || paperIds.length === 0) return;
    started.current = true;
    void runCheck();
  }, [dataset, paperIds.length, runCheck]);

  async function persistAndOpen(result: AnalysisResult) {
    setSaving(true);
    try {
      const saved = await services.analyses.saveToBox(result.id).then(unwrap);
      void queryClient.invalidateQueries({ queryKey: ['analyses', saved.box_id] });
      void queryClient.invalidateQueries({ queryKey: ['box', saved.box_id] });
      toast('success', '分析已保存', '已写入资料树的「分析记录」。');
      navigate(`/box/${saved.box_id}/analysis/${saved.id}`);
    } catch (cause) {
      toast('error', '保存分析失败', errorMessage(cause));
    } finally {
      setSaving(false);
    }
  }

  async function confirmPending() {
    if (!analysis) return;
    const checks = adaptComparabilityChecks(analysis.comparability_checks);
    const dimensions = pendingConfirmationDimensions(checks);
    if (dimensions.length === 0) {
      toast('info', '没有待确认维度', '当前记录可以直接保存或继续分析。');
      return;
    }
    // 后端 confirm 接口使用原始维度名（variable_meaning / experimental_conditions …），
    // 不能用前端归一化后的 meaning / condition。
    const rawDimensions = Array.from(
      new Set(
        (analysis.comparability_checks ?? [])
          .filter((item) =>
            ['conversion_required', 'needs_confirmation', 'not_reported'].includes(
              item.status,
            ),
          )
          .map((item) => item.dimension),
      ),
    );
    setSaving(true);
    try {
      const updated = await services.analyses
        .confirmComparability(analysis.id, { confirmed_dimensions: rawDimensions })
        .then(unwrap);
      setAnalysis(updated);
      toast('success', '已记录确认', '待定维度已标记为用户确认，原始依据仍保留。');
    } catch (cause) {
      toast('error', '确认失败', errorMessage(cause));
    } finally {
      setSaving(false);
    }
  }

  async function runSeparate() {
    if (!box_id || !dataset_id) return;
    setSaving(true);
    setError(null);
    try {
      const result = await services.analyses
        .create({
          box_id,
          analysis_type: 'separate_analysis',
          dataset_id,
          paper_ids: paperIds,
        })
        .then(unwrap);
      await persistAndOpen(result);
    } catch (cause) {
      setError(cause);
    } finally {
      setSaving(false);
    }
  }

  async function runSummary() {
    if (!box_id || !dataset_id) return;
    setSaving(true);
    setError(null);
    try {
      const result = await services.analyses
        .create({
          box_id,
          analysis_type: 'data_summary',
          dataset_id,
          paper_ids: paperIds,
        })
        .then(unwrap);
      await persistAndOpen(result);
    } catch (cause) {
      setError(cause);
    } finally {
      setSaving(false);
    }
  }

  if (!box_id || !dataset_id) return null;

  if (!datasets || !papers) {
    return (
      <WorkspacePage>
        <Skeleton className="h-4 w-24" />
        <Skeleton className="mt-4 h-8 w-2/3" />
        <Skeleton className="mt-6" variant="chart" />
      </WorkspacePage>
    );
  }

  if (!dataset) {
    return (
      <WorkspacePage>
        <ErrorState
          variant="full"
          title="数据集不存在"
          reason="这个数据集可能已被移除，或链接里的 ID 有误。"
          hint="返回盒子概览重新选择数据集。"
        />
        <Button asChild variant="secondary" className="mt-4">
          <Link to={`/box/${box_id}`}>返回盒子</Link>
        </Button>
      </WorkspacePage>
    );
  }

  const copy = error ? getApiErrorCopy(error) : null;
  const checks = analysis ? adaptComparabilityChecks(analysis.comparability_checks) : [];
  const pending = pendingConfirmationDimensions(checks);
  const comparable = analysis?.comparability_status === 'comparable';

  return (
    <WorkspacePage>
      <Link
        to={`/box/${box_id}/data/${dataset.id}`}
        className="inline-flex items-center gap-1.5 rounded-sm text-xs text-ink-secondary transition-colors duration-fast ease-standard hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
      >
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden />
        返回数据集
      </Link>

      <p className="lab-kicker mt-6">检查 · Comparability</p>
      <h1 className="mt-3 flex min-w-0 flex-wrap items-center gap-3 font-serif text-3xl leading-[1.1] tracking-[-0.03em] [overflow-wrap:anywhere] sm:text-4xl">
        {dataset.file_name}
        {analysis ? (
          <StatusBadge
            status={
              analysis.comparability_status === 'comparable'
                ? 'success'
                : analysis.comparability_status === 'not_comparable'
                  ? 'error'
                  : 'warn'
            }
          >
            {analysis.comparability_status === 'comparable'
              ? '条件一致'
              : analysis.comparability_status === 'not_comparable'
                ? '不可合并'
                : '待确认'}
          </StatusBadge>
        ) : null}
      </h1>

      <section className="mt-6 border border-border bg-surface px-4 py-4">
        <div className="flex flex-wrap items-center gap-3">
          <GitCompareArrows className="h-4 w-4 text-ink-muted" aria-hidden />
          <h2 className="text-sm font-medium text-ink">对比论文</h2>
          <span className="text-xs text-ink-muted">
            可比性检查只在本盒内进行；至少选择一篇已解析论文。
          </span>
        </div>
        {usablePapers.length === 0 ? (
          <p className="mt-3 text-xs leading-relaxed text-warn">
            盒子里还没有已解析的论文。请先导入论文并等待解析完成，再回来检查条件。
          </p>
        ) : (
          <div className="mt-3 grid gap-2 sm:grid-cols-2">
            {usablePapers.map((paper) => {
              const checked = paperIds.includes(paper.id);
              return (
                <label
                  key={paper.id}
                  className="flex cursor-pointer items-start gap-2 border border-border bg-bg px-3 py-2 text-xs text-ink-secondary"
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={running || saving}
                    className="mt-0.5 h-3.5 w-3.5 shrink-0"
                    onChange={(event) => {
                      setPaperIds((prev) =>
                        event.target.checked
                          ? [...prev, paper.id]
                          : prev.filter((id) => id !== paper.id),
                      );
                      setAnalysis(null);
                      started.current = false;
                    }}
                  />
                  <span className="min-w-0">
                    <span className="block truncate text-ink">
                      {paper.title ?? '未命名论文'}
                    </span>
                    <span className="mt-0.5 block lab-mono text-[9px] uppercase tracking-[0.08em] text-ink-muted">
                      {paper.processing_status}
                    </span>
                  </span>
                </label>
              );
            })}
          </div>
        )}
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            loading={running}
            disabled={running || saving || paperIds.length === 0}
            onClick={() => {
              setAnalysis(null);
              void runCheck();
            }}
          >
            重新检查
          </Button>
          {analysis ? (
            <>
              {pending.length > 0 ? (
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  loading={saving}
                  disabled={saving}
                  onClick={() => void confirmPending()}
                >
                  确认待定维度
                </Button>
              ) : null}
              <Button
                type="button"
                size="sm"
                loading={saving}
                disabled={saving}
                onClick={() => void persistAndOpen(analysis)}
              >
                保存到分析记录
              </Button>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={saving}
                onClick={() => void runSummary()}
              >
                生成数据摘要
              </Button>
              {!comparable ? (
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={saving}
                  onClick={() => void runSeparate()}
                >
                  改为分开分析
                </Button>
              ) : null}
            </>
          ) : null}
          {running ? (
            <span className="inline-flex items-center gap-1.5 text-xs text-ink-secondary">
              <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
              正在核对单位与实验条件…
            </span>
          ) : null}
        </div>
      </section>

      {copy ? (
        <ErrorState
          className="mt-6"
          variant="card"
          title={copy.title}
          reason={copy.reason}
          hint={copy.hint}
          code={error instanceof ApiCallError ? error.code : undefined}
          details={
            error instanceof ApiCallError
              ? `request_id: ${error.meta.request_id}`
              : undefined
          }
          onRetry={() => void runCheck()}
          retryable={error instanceof ApiCallError ? error.retryable : true}
          retrying={running}
        />
      ) : null}

      {analysis ? (
        <>
          <ComparabilityReport analysis={analysis} />
          {!comparable ? (
            <p className="mt-4 border-l-2 border-warn pl-3 text-xs leading-relaxed text-ink-secondary">
              条件不一致或仍有未确认差异时，系统不会把数据合并成一个拟合结果。
              可以保留「分开分析」，或补齐条件后重新检查。
            </p>
          ) : null}
        </>
      ) : !running && !copy ? (
        <p className="mt-6 text-sm text-ink-muted">
          选择对比论文后开始检查；系统会逐项核对含义、单位、条件、方法与样本范围。
        </p>
      ) : null}
    </WorkspacePage>
  );
}
