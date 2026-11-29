import { useEffect, useState } from 'react';
import {
  Blend,
  Calendar,
  Check,
  Hash,
  Loader2,
  Tag,
  Type,
  type LucideIcon,
} from 'lucide-react';
import type { DatasetColumn, VariableMapping } from '@/contracts/domain';
import type { Variable } from '@/contracts/domain';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { STANDARD_VARIABLES } from '@/lib/standard-variables';
import {
  ANALYSIS_ROLE_LABEL,
  defaultAnalysisRole,
  isRequiredMapping,
  type MappingDraft,
} from './mapping-utils';

const ROLE_LABEL: Record<string, string> = {
  independent: '自变量',
  dependent: '因变量',
  condition: '条件',
  identifier: '标识',
  other: '其他',
  unknown: '未识别',
};

const TYPE_ICON: Record<string, LucideIcon> = {
  number: Hash,
  category: Tag,
  datetime: Calendar,
  text: Type,
  mixed: Blend,
};

interface MappingRowProps {
  column: DatasetColumn;
  mapping: VariableMapping | undefined;
  paperVariables: Variable[];
  paperReady: boolean;
  paperHint: string;
  saving: boolean;
  standardVariables?: Array<{ name: string; label: string; unit: string | null }>;
  onSave: (draft: MappingDraft, review_status: 'pending' | 'confirmed') => void;
}

export function MappingRow({
  column,
  mapping,
  paperVariables,
  paperReady,
  paperHint,
  saving,
  standardVariables,
  onSave,
}: MappingRowProps) {
  const [draft, setDraft] = useState<MappingDraft>({
    standard_name: mapping?.standard_name ?? '',
    dataset_unit: mapping?.dataset_unit ?? column.unit,
    paper_variable_name: mapping?.paper_variable_name ?? '',
    paper_unit: mapping?.paper_unit ?? null,
    role: mapping?.role ?? defaultAnalysisRole(column),
  });
  const [touched, setTouched] = useState(false);

  useEffect(() => {
    setDraft({
      standard_name: mapping?.standard_name ?? '',
      dataset_unit: mapping?.dataset_unit ?? column.unit,
      paper_variable_name: mapping?.paper_variable_name ?? '',
      paper_unit: mapping?.paper_unit ?? null,
      role: mapping?.role ?? defaultAnalysisRole(column),
    });
    // 仅在映射身份变化时重置，避免乐观更新打断输入。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mapping?.id]);

  const required = isRequiredMapping(column);
  const Icon = TYPE_ICON[column.data_type] ?? Type;
  const status = !required
    ? 'optional'
    : (mapping?.review_status ?? 'pending') === 'confirmed'
      ? 'confirmed'
      : 'pending';
  const showSuggestion =
    !touched && (mapping?.confidence ?? 0) > 0 && Boolean(mapping?.standard_name);

  function commit(next: MappingDraft, review_status: 'pending' | 'confirmed') {
    if (!next.standard_name.trim()) return;
    onSave(next, review_status);
  }

  function update(patch: Partial<MappingDraft>) {
    const next = { ...draft, ...patch };
    setDraft(next);
    setTouched(true);
    commit(next, 'pending');
  }

  const standardOptions =
    draft.standard_name &&
    !(standardVariables ?? STANDARD_VARIABLES).some(
      (item) => item.name === draft.standard_name,
    )
      ? [
          { name: draft.standard_name, label: draft.standard_name, unit: null },
          ...(standardVariables ?? STANDARD_VARIABLES),
        ]
      : (standardVariables ?? STANDARD_VARIABLES);

  const paperOptions =
    draft.paper_variable_name &&
    !paperVariables.some((item) => item.name === draft.paper_variable_name)
      ? [
          {
            name: draft.paper_variable_name,
            unit: draft.paper_unit,
            label: draft.paper_variable_name,
          },
          ...paperVariables.map((item) => ({
            name: item.name,
            unit: item.unit,
            label: item.unit ? `${item.name} · ${item.unit}` : item.name,
          })),
        ]
      : paperVariables.map((item) => ({
          name: item.name,
          unit: item.unit,
          label: item.unit ? `${item.name} · ${item.unit}` : item.name,
        }));

  const inputClass =
    'h-8 w-full rounded-sm border border-border bg-surface px-2 text-xs text-ink transition-colors duration-fast ease-standard hover:border-ink-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent-ring disabled:pointer-events-none disabled:opacity-50';

  return (
    <div
      data-column-name={column.name}
      className={cn(
        'grid gap-3 border-l-2 px-3 py-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)_auto]',
        status === 'confirmed' && 'border-success',
        status === 'pending' && 'border-warn',
        status === 'optional' && 'border-border',
      )}
    >
      <div className="min-w-0">
        <p className="flex items-center gap-1.5 truncate text-sm text-ink">
          <Icon className="h-3.5 w-3.5 shrink-0 text-ink-muted" aria-hidden />
          {column.display_name || column.name}
        </p>
        <p className="mt-0.5 truncate font-mono text-[11px] text-ink-muted">{column.name}</p>
        <p className="mt-1 text-[11px] text-ink-muted">
          {ROLE_LABEL[column.role] ?? column.role}
        </p>
      </div>

      {required ? (
        <div className="grid gap-2 sm:grid-cols-2">
          <div>
            <label className="text-[11px] text-ink-muted" htmlFor={`std-${column.name}`}>
              标准变量
            </label>
            <select
              id={`std-${column.name}`}
              value={draft.standard_name}
              disabled={saving}
              className={inputClass}
              onChange={(event) => update({ standard_name: event.target.value })}
            >
              <option value="">请选择</option>
              {standardOptions.map((item) => (
                <option key={item.name} value={item.name}>
                  {item.label === item.name ? item.name : `${item.label}（${item.name}）`}
                </option>
              ))}
            </select>
            {showSuggestion ? (
              <p className="mt-1 text-[11px] text-ink-muted">
                建议（置信度 {Math.round((mapping?.confidence ?? 0) * 100)}%）
              </p>
            ) : null}
          </div>

          <div>
            <label className="text-[11px] text-ink-muted" htmlFor={`paper-${column.name}`}>
              论文变量
            </label>
            <select
              id={`paper-${column.name}`}
              value={draft.paper_variable_name}
              disabled={saving || !paperReady}
              title={paperReady ? undefined : paperHint}
              className={inputClass}
              onChange={(event) => {
                const selected = paperVariables.find((item) => item.name === event.target.value);
                update({
                  paper_variable_name: event.target.value,
                  paper_unit: selected?.unit ?? null,
                });
              }}
            >
              <option value="">{paperReady ? '无' : '待论文实验信息提取完成'}</option>
              {paperOptions.map((item) => (
                <option key={item.name} value={item.name}>
                  {item.label}
                </option>
              ))}
            </select>
          </div>

          <div className="sm:col-span-2">
            <label className="text-[11px] text-ink-muted" htmlFor={`unit-${column.name}`}>
              单位
            </label>
            <input
              id={`unit-${column.name}`}
              value={draft.dataset_unit ?? ''}
              disabled={saving}
              placeholder="如 % / °C / h"
              className={inputClass}
              onChange={(event) => {
                setDraft({ ...draft, dataset_unit: event.target.value || null });
                setTouched(true);
              }}
              onBlur={() => {
                const baseline = mapping?.dataset_unit ?? column.unit;
                if ((draft.dataset_unit ?? null) !== (baseline ?? null)) {
                  commit(draft, 'pending');
                }
              }}
            />
          </div>

          <div className="sm:col-span-2">
            <label className="text-[11px] text-ink-muted" htmlFor={`role-${column.name}`}>
              分析角色
            </label>
            <select
              id={`role-${column.name}`}
              value={draft.role}
              disabled={saving}
              className={inputClass}
              onChange={(event) => {
                const role = event.target.value as MappingDraft['role'];
                update({ role });
              }}
            >
              {(Object.keys(ANALYSIS_ROLE_LABEL) as MappingDraft['role'][]).map((role) => (
                <option key={role} value={role}>
                  {ANALYSIS_ROLE_LABEL[role]}
                </option>
              ))}
            </select>
          </div>
        </div>
      ) : (
        <p className="self-center text-xs text-ink-muted">
          该列角色为「{ROLE_LABEL[column.role] ?? column.role}」，无需映射。
        </p>
      )}

      <div className="flex items-center gap-2 lg:flex-col lg:items-end lg:justify-between">
        <span
          className={cn(
            'inline-flex items-center gap-1 text-[11px]',
            status === 'confirmed' && 'text-success',
            status === 'pending' && 'text-warn',
            status === 'optional' && 'text-ink-muted',
          )}
        >
          {status === 'confirmed' ? <Check className="h-3 w-3" aria-hidden /> : null}
          {status === 'optional' ? '无需映射' : status === 'confirmed' ? '已确认' : '待确认'}
        </span>
        {required ? (
          <Button
            type="button"
            variant="secondary"
            size="sm"
            loading={saving}
            disabled={saving || !draft.standard_name.trim()}
            onClick={() => commit(draft, 'confirmed')}
          >
            确认本行
          </Button>
        ) : null}
        {saving ? <Loader2 className="h-3 w-3 animate-spin text-ink-muted" aria-hidden /> : null}
      </div>
    </div>
  );
}
