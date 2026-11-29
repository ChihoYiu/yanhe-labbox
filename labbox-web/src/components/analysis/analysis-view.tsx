import { Link } from 'react-router-dom';
import { useRef } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Download, LineChart } from 'lucide-react';
import { services } from '@/services';
import { ApiCallError, unwrap } from '@/lib/errors';
import { getApiErrorCopy } from '@/lib/api-error-copy';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { ErrorState } from '@/components/ui/error-state';
import { StatusBadge } from '@/components/ui/status-badge';
import { EvidenceLink } from '@/components/common/evidence-link';
import { AnalysisChart } from '@/components/analysis/analysis-chart';
import { ComparabilityReport } from '@/components/analysis/comparability-report';
import { DetailSkeleton, formatDateTime, WorkspacePage } from '@/pages/box/page-shell';

const TYPE_LABEL: Record<string, string> = {
  data_summary: '数据摘要',
  comparability_check: '可比性检查',
  curve_fit: '合并拟合',
  separate_analysis: '分开分析',
  paper_comparison: '论文对比',
};

const METRIC_LABEL: Record<string, string> = {
  n: '样本数',
  r2: 'R²',
  slope: '斜率',
  intercept: '截距',
};

function formatMetric(value: number | string | null): string {
  if (value === null) return '—';
  if (typeof value === 'string') return value;
  return Number.isInteger(value) ? String(value) : String(Number(value.toFixed(3)));
}

export function AnalysisView({ analysis_id }: { analysis_id: string }) {
  const chartRef = useRef<HTMLDivElement>(null);
  const query = useQuery({
    queryKey: ['analysis', analysis_id],
    queryFn: ({ signal }) =>
      services.analyses.getAnalysis(analysis_id, { signal }).then(unwrap),
    enabled: Boolean(analysis_id),
    staleTime: 0,
  });

  if (query.isPending) return <DetailSkeleton />;

  if (query.error) {
    const copy = getApiErrorCopy(query.error);
    return (
      <WorkspacePage>
        <ErrorState
          variant="full"
          title={copy.title}
          reason={copy.reason}
          hint={copy.hint}
          code={query.error instanceof ApiCallError ? query.error.code : undefined}
          details={
            query.error instanceof ApiCallError
              ? `request_id: ${query.error.meta.request_id}`
              : undefined
          }
          onRetry={() => void query.refetch()}
          retryable={
            query.error instanceof ApiCallError ? query.error.retryable : true
          }
          retrying={query.isFetching}
        />
      </WorkspacePage>
    );
  }

  const analysis = query.data;
  const isComparability = analysis.analysis_type === 'comparability_check';
  const comparabilityChecks = analysis.comparability_checks ?? [];
  const chart = analysis.charts[0] ?? null;
  const points =
    chart?.point_count ??
    chart?.series.reduce((sum, series) => sum + series.points.length, 0) ??
    0;
  const isEmpty = analysis.metrics.length === 0 && points === 0;
  const dataset_id = analysis.dataset_ids[0];

  function exportChartSvg() {
    const svg = chartRef.current?.querySelector('svg');
    if (!svg) return;
    const clone = svg.cloneNode(true) as SVGElement;
    clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
    const blob = new Blob([new XMLSerializer().serializeToString(clone)], {
      type: 'image/svg+xml;charset=utf-8',
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `${analysis.title || 'analysis'}-chart.svg`;
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <WorkspacePage>
      <p className="lab-kicker">分析记录 · Analysis</p>
      <h1 className="mt-3 flex min-w-0 flex-wrap items-center gap-3 font-serif text-3xl leading-[1.1] tracking-[-0.03em] [overflow-wrap:anywhere] sm:text-4xl">
        {analysis.title}
        <StatusBadge
          status={
            isComparability
              ? analysis.comparability_status === 'comparable'
                ? 'success'
                : analysis.comparability_status === 'not_comparable'
                  ? 'error'
                  : 'warn'
              : 'info'
          }
        >
          {isComparability
            ? analysis.comparability_status === 'comparable'
              ? '条件一致'
              : analysis.comparability_status === 'not_comparable'
                ? '不可合并'
                : '待确认'
            : (TYPE_LABEL[analysis.analysis_type] ?? analysis.analysis_type)}
        </StatusBadge>
      </h1>
      <p className="lab-mono mt-3 text-[10px] uppercase tracking-[0.1em] text-ink-muted">
        生成于 {formatDateTime(analysis.created_at)}
        {analysis.method ? ` / ${analysis.method}` : ''}
        {dataset_id ? (
          <>
            {' / '}
            <Link
              to={`/box/${analysis.box_id}/data/${dataset_id}`}
              className="text-ink-secondary underline-offset-4 transition-colors duration-fast ease-out hover:text-accent-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
            >
              查看对应数据集
            </Link>
          </>
        ) : null}
      </p>

      {analysis.summary ? (
        <p
          className="lab-measure mt-6 border-l-2 pl-4 text-[15px] leading-7 text-ink-secondary"
          style={{ borderImage: 'var(--spectrum-gradient) 1' }}
        >
          {analysis.summary}
        </p>
      ) : null}

      {analysis.warnings && analysis.warnings.length > 0 ? (
        <div
          role="status"
          className="mt-4 border-t border-warn bg-surface px-3 py-2 text-xs leading-relaxed text-ink-secondary"
        >
          <span className="lab-mono mr-2 text-[9px] uppercase tracking-[0.1em] text-warn">
            边界提示
          </span>
          {analysis.warnings.join('；')}
        </div>
      ) : null}

      {isComparability && comparabilityChecks.length > 0 ? (
        <ComparabilityReport analysis={analysis} compact />
      ) : isEmpty ? (
        <EmptyState
          className="mt-8"
          icon={LineChart}
          title="这条分析没有可展示的结果"
          description="结果里既没有指标也没有数据点。可以回到数据集重新生成，或检查上游可比性结论。"
        />
      ) : (
        <>
          {analysis.metrics.length > 0 ? (
            <section className="mt-10">
              <div className="flex items-end justify-between border-b border-border pb-2">
                <div>
                  <p className="lab-kicker">Metrics</p>
                  <h2 className="mt-1 font-serif text-2xl tracking-[-0.02em] text-ink">指标</h2>
                </div>
                <span className="lab-mono text-[10px] text-ink-muted">{analysis.metrics.length}</span>
              </div>
              <div className="mt-3 grid border-y border-border sm:grid-cols-4">
                {analysis.metrics.map((metric, index) => (
                  <div
                    key={metric.name}
                    className="border-b border-border px-4 py-4 last:border-b-0 sm:border-b-0 sm:border-r sm:last:border-r-0"
                  >
                    <span className="flex items-center gap-1.5">
                      <span
                        className="h-1.5 w-1.5 rotate-45"
                        style={{ background: `var(--spectrum-${(index % 5) + 1})` }}
                        aria-hidden
                      />
                      <span className="lab-mono text-[9px] uppercase tracking-[0.12em] text-ink-muted">
                        {metric.label ?? METRIC_LABEL[metric.name] ?? metric.name}
                      </span>
                    </span>
                    <p className="mt-2 font-serif text-3xl leading-none text-ink nums">
                      {formatMetric(metric.value)}
                      {metric.unit ? (
                        <span className="lab-mono ml-1 text-xs text-ink-muted">{metric.unit}</span>
                      ) : null}
                    </p>
                  </div>
                ))}
              </div>
            </section>
          ) : null}

          {chart ? (
            <section className="mt-10">
              <div className="flex items-end justify-between border-b border-border pb-2">
                <div>
                  <p className="lab-kicker">Figure</p>
                  <h2 className="mt-1 font-serif text-2xl tracking-[-0.02em] text-ink">图表</h2>
                </div>
                <div className="flex items-center gap-2">
                  <span className="lab-mono text-[10px] text-ink-muted">{chart.kind}</span>
                  <Button variant="ghost" size="sm" className="h-7 px-2 text-[11px]" onClick={exportChartSvg}>
                    <Download className="h-3 w-3" aria-hidden />
                    导出 SVG
                  </Button>
                </div>
              </div>
              <div ref={chartRef} className="mt-3 border border-border bg-surface px-3 py-4">
                <p className="mb-3 font-serif text-lg text-ink">{chart.title || '分析图表'}</p>
                <AnalysisChart chart={chart} />
                <p className="lab-mono mt-2 text-[10px] uppercase tracking-[0.08em] text-ink-muted">
                  {chart.x_label}
                  {chart.x_unit ? ` (${chart.x_unit})` : ''} vs {chart.y_label}
                  {chart.y_unit ? ` (${chart.y_unit})` : ''} / {chart.series.length}{' '}
                  series / {points} points
                </p>
                {chart.note ? (
                  <p className="mt-2 max-w-[72ch] text-xs leading-6 text-ink-muted">{chart.note}</p>
                ) : null}
              </div>
            </section>
          ) : null}
        </>
      )}

      {analysis.evidence_ids.length > 0 ? (
        <section className="mt-10 border-t border-border pt-5">
          <p className="lab-kicker">Evidence</p>
          <h2 className="mt-1 font-serif text-2xl tracking-[-0.02em] text-ink">来源依据</h2>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            {analysis.evidence_ids.slice(0, 12).map((evidence_id, index) => (
              <EvidenceLink
                key={evidence_id}
                evidence_id={evidence_id}
                variant="badge"
                label={String(index + 1)}
              />
            ))}
          </div>
        </section>
      ) : null}

      {analysis.limitations.length > 0 ? (
        <section className="mt-10 border-t border-border pt-5">
          <p className="lab-kicker">Limitations</p>
          <h2 className="mt-1 font-serif text-2xl tracking-[-0.02em] text-ink">限制</h2>
          <ul className="mt-3 space-y-2">
            {analysis.limitations.map((item) => (
              <li
                key={item}
                className="flex gap-3 text-sm leading-6 text-ink-secondary"
              >
                <span
                  className="lab-mono mt-0.5 shrink-0 text-[9px] text-accent-ink"
                  aria-hidden
                >
                  —
                </span>
                {item}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </WorkspacePage>
  );
}
