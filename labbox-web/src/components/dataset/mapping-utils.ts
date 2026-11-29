import type {
  ConversionOperator,
  DatasetColumn,
  VariableMapping,
} from '@/contracts/domain';

export interface ConversionSnapshot {
  factor: number | null;
  operator: ConversionOperator | null;
  confirmed: boolean;
  markedIncomparable: boolean;
}

export interface MappingDraft {
  standard_name: string;
  dataset_unit: string | null;
  paper_variable_name: string;
  paper_unit: string | null;
  role: 'x' | 'y' | 'group' | 'value';
}

/** 数据集列角色 → 后端分析角色。用户可在映射行里再改。 */
export function defaultAnalysisRole(
  column: DatasetColumn,
): 'x' | 'y' | 'group' | 'value' {
  if (column.role === 'condition') return 'group';
  if (column.role === 'independent') return 'x';
  if (column.role === 'dependent') return 'y';
  return 'value';
}

export const ANALYSIS_ROLE_LABEL: Record<MappingDraft['role'], string> = {
  x: '自变量 x',
  y: '因变量 y',
  group: '分组 group',
  value: '数值 value',
};

/** 四件套收口：组件不直接读可选字段。 */
export function extractConversion(
  mapping: VariableMapping | null | undefined,
): ConversionSnapshot {
  return {
    factor: mapping?.conversion_factor ?? null,
    operator: mapping?.conversion_operator ?? null,
    confirmed: mapping?.conversion_confirmed_by_user ?? false,
    markedIncomparable: mapping?.conversion_marked_incomparable ?? false,
  };
}

export function hasConfirmedMapping(
  mapping: VariableMapping | null | undefined,
): boolean {
  if (!mapping) return false;
  // 标记为不可比的列不再要求 confirmed，但会带标记进入 P13。
  if (extractConversion(mapping).markedIncomparable) return true;
  return mapping.review_status === 'confirmed';
}

export function isRequiredMapping(column: DatasetColumn): boolean {
  return column.role !== 'identifier' && column.role !== 'other';
}

export function mappingByColumn(
  mappings: VariableMapping[] | undefined,
): Map<string, VariableMapping> {
  return new Map((mappings ?? []).map((mapping) => [mapping.column_name, mapping]));
}

export function countPendingRequired(
  columns: DatasetColumn[],
  mappings: VariableMapping[] | undefined,
): number {
  const byColumn = mappingByColumn(mappings);
  return columns.filter(
    (column) =>
      isRequiredMapping(column) && !hasConfirmedMapping(byColumn.get(column.name)),
  ).length;
}
