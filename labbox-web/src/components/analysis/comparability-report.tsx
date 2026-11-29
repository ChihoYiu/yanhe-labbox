import type { AnalysisResult } from '@/contracts/domain';
import {
  COMPARABILITY_DIMENSION_LABEL,
  COMPARABILITY_DIMENSIONS,
  adaptComparabilityChecks,
  isComparabilityLevel,
} from '@/lib/adapters/comparability';
import { EvidenceLink } from '@/components/common/evidence-link';
import { StatusBadge, type StatusKind } from '@/components/ui/status-badge';
import { cn } from '@/lib/utils';

const LEVEL: Record<string, { kind: StatusKind; label: string; hint: string }> = {
  comparable: {
    kind: 'success',
    label: '条件一致',
    hint: '现有资料与数据在已检查维度上一致，可以继续合并分析。',
  },
  needs_confirmation: {
    kind: 'warn',
    label: '待确认',
    hint: '仍有维度无法自动判断；请逐项核对后再决定是否合并。',
  },
  not_comparable: {
    kind: 'error',
    label: '不可合并',
    hint: '存在实质差异；应保留分别分析的结论，不要强行合并或拟合。',
  },
};

export function ComparabilityReport({
  analysis,
  compact = false,
}: {
  analysis: AnalysisResult;
  compact?: boolean;
}) {
  const checks = adaptComparabilityChecks(analysis.comparability_checks);
  const groups = COMPARABILITY_DIMENSIONS.map((dimension) => ({
    dimension,
    label: COMPARABILITY_DIMENSION_LABEL[dimension],
    items: checks.filter((item) => item.dimension === dimension),
  })).filter((group) => group.items.length > 0);
  const level = isComparabilityLevel(analysis.comparability_status)
    ? analysis.comparability_status
    : 'needs_confirmation';
  const copy = LEVEL[level];

  return (
    <section className={cn(!compact && 'mt-8')}>
      <div className="flex flex-wrap items-center gap-3 border-b border-border pb-3">
        <p className="lab-kicker">Comparability</p>
        <h2 className="font-serif text-2xl tracking-[-0.02em] text-ink">可比性检查</h2>
        <StatusBadge status={copy.kind}>{copy.label}</StatusBadge>
        <span className="lab-mono ml-auto text-[10px] uppercase tracking-[0.1em] text-ink-muted">
          {checks.length} 项
        </span>
      </div>

      <p className="lab-measure mt-4 border-l border-accent pl-4 text-sm leading-7 text-ink-secondary">
        {analysis.summary || copy.hint}
      </p>

      {analysis.warnings && analysis.warnings.length > 0 ? (
        <div
          role="status"
          className="mt-3 border-t border-warn bg-surface px-3 py-2 text-xs leading-relaxed text-ink-secondary"
        >
          <span className="lab-mono mr-2 text-[9px] uppercase tracking-[0.1em] text-warn">
            边界提示
          </span>
          {analysis.warnings.join('；')}
        </div>
      ) : null}

      {groups.length === 0 ? (
        <p className="mt-4 text-sm text-ink-muted">
          后端没有返回逐项核对结果；请确认变量映射与论文实验信息是否已生成。
        </p>
      ) : (
        <div className="mt-5 space-y-6">
          {groups.map((group) => (
            <div key={group.dimension}>
              <h3 className="lab-mono text-[10px] uppercase tracking-[0.14em] text-ink-muted">
                {group.label}
              </h3>
              <div className="mt-2 divide-y divide-border border border-border bg-surface">
                {group.items.map((item) => {
                  const pending = item.pending;
                  const statusLabel = item.status_label;
                  const itemLabel = item.item_label;
                  return (
                    <div key={item.key} className="px-3 py-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm text-ink">{itemLabel}</span>
                        <span
                          className={cn(
                            'lab-mono border px-1.5 py-0.5 text-[9px] uppercase tracking-[0.08em]',
                            item.verdict === 'match'
                              ? 'border-success text-success'
                              : pending
                                ? 'border-warn text-warn'
                                : 'border-border text-ink-muted',
                          )}
                        >
                          {statusLabel}
                        </span>
                      </div>
                      <dl className="mt-2 grid gap-1 text-xs leading-6 text-ink-secondary sm:grid-cols-[5rem_minmax(0,1fr)]">
                        <dt className="text-ink-muted">数据侧</dt>
                        <dd className="min-w-0 break-words">{item.user_value ?? '未报告'}</dd>
                        <dt className="text-ink-muted">论文侧</dt>
                        <dd className="min-w-0 break-words">{item.paper_value ?? '未报告'}</dd>
                        {item.reason ? (
                          <>
                            <dt className="text-ink-muted">说明</dt>
                            <dd className="min-w-0 break-words">{item.reason}</dd>
                          </>
                        ) : null}
                      </dl>
                      {item.evidence_ids.length > 0 ? (
                        <div className="mt-2 flex flex-wrap items-center gap-2">
                          <span className="lab-mono text-[9px] uppercase tracking-[0.08em] text-ink-muted">
                            论文依据
                          </span>
                          {item.evidence_ids.slice(0, 4).map((evidence_id, index) => (
                            <EvidenceLink
                              key={evidence_id}
                              evidence_id={evidence_id}
                              variant="badge"
                              label={String(index + 1)}
                            />
                          ))}
                        </div>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}

      <p className="mt-4 text-xs leading-relaxed text-ink-muted">{copy.hint}</p>
    </section>
  );
}
