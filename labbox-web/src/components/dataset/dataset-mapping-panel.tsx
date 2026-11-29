import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowRight, Check, Loader2 } from 'lucide-react';
import type { Dataset, VariableMapping } from '@/contracts/domain';
import { services } from '@/services';
import type { SaveVariableMappingInput } from '@/services/types';
import { ApiCallError, errorMessage, unwrap } from '@/lib/errors';
import { toast } from '@/components/ui/toast';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { ErrorState } from '@/components/ui/error-state';
import { Skeleton } from '@/components/ui/skeleton';
import { useWorkspaceContext } from '@/pages/box/workspace-context';
import { cn } from '@/lib/utils';
import { MappingRow } from './mapping-row';
import {
  countPendingRequired,
  extractConversion,
  isRequiredMapping,
  mappingByColumn,
  type MappingDraft,
} from './mapping-utils';

const STEPS = ['映射', '检查', '拟合'] as const;

export function DatasetMappingPanel({
  dataset,
  onNext,
}: {
  dataset: Dataset;
  onNext?: () => void;
}) {
  const { box_id, papers } = useWorkspaceContext();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const mappingsKey = ['mappings', dataset.id] as const;
  const [selectedPaperId, setSelectedPaperId] = useState('');

  const mappingsQuery = useQuery({
    queryKey: mappingsKey,
    queryFn: ({ signal }) =>
      services.datasets.listVariableMappings(dataset.id, { signal }).then(unwrap),
    staleTime: 10_000,
  });

  const standardVariablesQuery = useQuery({
    queryKey: ['standard-variables', box_id],
    queryFn: ({ signal }) =>
      services.datasets.listStandardVariables(box_id, { signal }).then(unwrap),
    staleTime: 30 * 60_000,
    retry: false,
  });

  const mappings = mappingsQuery.data;

  useEffect(() => {
    if (selectedPaperId) return;
    const fromMapping = mappings?.find((mapping) => mapping.paper_id)?.paper_id;
    const fallback = fromMapping ?? papers?.[0]?.id ?? '';
    if (fallback) setSelectedPaperId(fallback);
  }, [mappings, papers, selectedPaperId]);

  const paperQuery = useQuery({
    queryKey: ['experiment', selectedPaperId],
    queryFn: ({ signal }) =>
      services.papers.getExperimentInfo(selectedPaperId, { signal }).then(unwrap),
    enabled: Boolean(selectedPaperId),
    staleTime: 5 * 60_000,
    retry: false,
  });

  const paperReady = Boolean(paperQuery.data);
  const paperVariables = paperQuery.data?.variables ?? [];
  const paperHint = paperQuery.error
    ? '待论文实验信息提取完成'
    : '请选择对比论文以加载论文变量';

  const saveMutation = useMutation({
    mutationFn: (input: SaveVariableMappingInput) =>
      services.datasets.saveMapping(input).then(unwrap),
    onMutate: async (input) => {
      await queryClient.cancelQueries({ queryKey: mappingsKey });
      const previous = queryClient.getQueryData<VariableMapping[]>(mappingsKey) ?? [];
      const current = previous.find(
        (item) => item.id === input.id || item.column_name === input.column_name,
      );
      const optimistic: VariableMapping = {
        id: input.id ?? `tmp-${input.column_name}`,
        ...input,
        confidence: input.confidence ?? current?.confidence ?? 0,
        conversion_factor: input.conversion_factor ?? null,
        conversion_operator: input.conversion_operator ?? null,
        conversion_confirmed_by_user: input.conversion_confirmed_by_user ?? false,
        conversion_marked_incomparable: input.conversion_marked_incomparable ?? false,
      };
      queryClient.setQueryData<VariableMapping[]>(mappingsKey, [
        ...previous.filter(
          (item) => item.id !== optimistic.id && item.column_name !== optimistic.column_name,
        ),
        optimistic,
      ]);
      return { previous };
    },
    onError: (error, _input, context) => {
      if (context?.previous) queryClient.setQueryData(mappingsKey, context.previous);
      toast('error', '映射保存失败', errorMessage(error));
    },
    onSuccess: (saved) => {
      queryClient.setQueryData<VariableMapping[]>(mappingsKey, (previous) => [
        ...(previous ?? []).filter(
          (item) => item.id !== saved.id && item.column_name !== saved.column_name,
        ),
        saved,
      ]);
      void queryClient.invalidateQueries({ queryKey: ['datasets', box_id] });
      void queryClient.invalidateQueries({ queryKey: ['box', box_id] });
    },
  });

  const byColumn = useMemo(() => mappingByColumn(mappings), [mappings]);
  const pendingCount = countPendingRequired(dataset.columns, mappings);
  const requiredCount = dataset.columns.filter(isRequiredMapping).length;
  const savingColumn = saveMutation.isPending
    ? saveMutation.variables?.column_name
    : null;

  function handleSave(
    column: Dataset['columns'][number],
    draft: MappingDraft,
    review_status: 'pending' | 'confirmed',
  ) {
    if (!selectedPaperId) {
      toast('error', '请先选择对比论文', '映射需要绑定论文变量。');
      return;
    }
    if (!draft.standard_name.trim()) {
      toast('error', '请选择标准变量', '标准变量为空时无法保存映射。');
      return;
    }
    const existing = byColumn.get(column.name);
    const conversion = extractConversion(existing);
    saveMutation.mutate({
      id: existing?.id,
      box_id,
      dataset_id: dataset.id,
      column_name: column.name,
      standard_name: draft.standard_name,
      dataset_unit: draft.dataset_unit,
      paper_variable_name: draft.paper_variable_name,
      paper_unit: draft.paper_unit,
      paper_id: existing?.paper_id ?? selectedPaperId,
      role: draft.role,
      data_type: column.data_type,
      confidence: existing?.confidence ?? 0,
      review_status,
      conversion_factor: conversion.factor,
      conversion_operator: conversion.operator,
      conversion_confirmed_by_user: conversion.confirmed,
      conversion_marked_incomparable: conversion.markedIncomparable,
    });
  }

  function handleNext() {
    if (pendingCount > 0) return;
    if (!selectedPaperId) {
      toast('error', '请先选择对比论文', '可比性检查需要至少一篇盒内论文作为对照。');
      return;
    }
    if (onNext) {
      onNext();
      return;
    }
    navigate(`/box/${box_id}/compare/${dataset.id}?paper_id=${encodeURIComponent(selectedPaperId)}`);
  }

  return (
    <section className="mt-8">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
        <div>
          <p className="lab-kicker">Mapping</p>
          <h2 className="mt-1 font-serif text-2xl tracking-[-0.02em] text-ink">变量映射</h2>
        </div>
        <label className="lab-mono flex items-center gap-2 text-[10px] uppercase tracking-[0.1em] text-ink-secondary">
          对比论文
          <select
            value={selectedPaperId}
            onChange={(event) => setSelectedPaperId(event.target.value)}
            className="h-8 max-w-[220px] rounded-sm border border-border bg-surface px-2 text-[11px] text-ink transition-colors duration-fast ease-out hover:border-ink-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent-ring"
          >
            <option value="">请选择</option>
            {(papers ?? []).map((item) => (
              <option key={item.id} value={item.id}>
                {item.title ?? '未命名论文'}
              </option>
            ))}
          </select>
        </label>
      </div>

      <ol className="lab-mono mt-4 flex items-center gap-2 text-[10px] uppercase tracking-[0.1em]" aria-label="映射与检查步骤">
        {STEPS.map((step, index) => (
          <li key={step} className="flex items-center gap-2">
            <button
              type="button"
              aria-current={index === 0 ? 'step' : undefined}
              onClick={() => {
                if (index > 0) toast('info', '先完成映射', '所有必需列确认后才能进入下一步。');
              }}
              className={cn(
                'inline-flex h-6 items-center gap-1.5 rounded-sm px-2 transition-colors duration-fast ease-standard',
                'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring',
                index === 0
                  ? 'bg-accent-soft text-accent'
                  : 'cursor-default text-ink-muted',
              )}
            >
              {index === 0 ? <Check className="h-3 w-3" aria-hidden /> : null}
              {index + 1}. {step}
            </button>
            {index < STEPS.length - 1 ? (
              <ArrowRight className="h-3 w-3 text-ink-muted" aria-hidden />
            ) : null}
          </li>
        ))}
      </ol>

      {mappingsQuery.isPending ? (
        <div className="mt-4 space-y-2" role="status">
          {[0, 1, 2].map((index) => (
            <Skeleton key={index} variant="table-row" />
          ))}
        </div>
      ) : mappingsQuery.error ? (
        <ErrorState
          className="mt-4"
          variant="card"
          title="变量映射加载失败"
          reason={errorMessage(mappingsQuery.error)}
          hint="检查网络后重试；已保存的映射不会丢失。"
          code={
            mappingsQuery.error instanceof ApiCallError
              ? mappingsQuery.error.code
              : undefined
          }
          onRetry={() => void mappingsQuery.refetch()}
          retryable={
            mappingsQuery.error instanceof ApiCallError
              ? mappingsQuery.error.retryable
              : true
          }
          retrying={mappingsQuery.isFetching}
        />
      ) : requiredCount === 0 ? (
        <EmptyState
          className="mt-4"
          title="没有需要映射的列"
          description="所有列都是标识或其他角色，可直接进入检查。"
          action={<Button onClick={handleNext}>下一步：检查可比性</Button>}
        />
      ) : (
        <div className="mt-4 overflow-hidden border border-border bg-surface">
          <div className="divide-y divide-border">
            {dataset.columns.map((column) => (
              <MappingRow
                key={column.name}
                column={column}
                mapping={byColumn.get(column.name)}
                paperVariables={paperVariables}
                paperReady={paperReady}
                paperHint={paperHint}
                standardVariables={standardVariablesQuery.data}
                saving={savingColumn === column.name}
                onSave={(draft, status) => handleSave(column, draft, status)}
              />
            ))}
          </div>
        </div>
      )}

      <div className="mt-4 flex flex-wrap items-center justify-end gap-3">
        {saveMutation.isPending ? (
          <span className="inline-flex items-center gap-1.5 text-xs text-ink-secondary">
            <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
            正在保存映射…
          </span>
        ) : pendingCount > 0 ? (
          <span className="lab-mono text-[10px] uppercase tracking-[0.08em] text-warn">还剩 {pendingCount} 项未确认</span>
        ) : (
          <span className="lab-mono text-[10px] uppercase tracking-[0.08em] text-success">映射已就绪</span>
        )}
        <Button
          type="button"
          disabled={mappingsQuery.isPending || pendingCount > 0}
          onClick={handleNext}
        >
          下一步：检查可比性
        </Button>
      </div>
    </section>
  );
}

