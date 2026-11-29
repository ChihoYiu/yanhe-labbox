import type {
  AnalysisResult,
  ComparabilityMetric,
  CompatibilityDimension,
  CompatibilityLevel,
  CompatibilityVerdict,
  RawComparabilityCheck,
} from '@/contracts/domain';

export const COMPARABILITY_DIMENSIONS: CompatibilityDimension[] = [
  'meaning',
  'unit',
  'condition',
  'method',
  'sample',
];

export const COMPARABILITY_DIMENSION_LABEL: Record<CompatibilityDimension, string> = {
  meaning: '含义',
  unit: '单位',
  condition: '条件',
  method: '方法',
  sample: '样本',
};

const VERDICTS: CompatibilityVerdict[] = ['match', 'convert', 'unknown'];
const LEVELS: CompatibilityLevel[] = ['comparable', 'needs_confirmation', 'not_comparable'];

const DIMENSION_ALIASES: Record<string, CompatibilityDimension> = {
  meaning: 'meaning',
  definition: 'meaning',
  variable_meaning: 'meaning',
  含义: 'meaning',
  unit: 'unit',
  units: 'unit',
  单位: 'unit',
  condition: 'condition',
  conditions: 'condition',
  experimental_conditions: 'condition',
  条件: 'condition',
  method: 'method',
  methods: 'method',
  measurement_method: 'method',
  方法: 'method',
  sample: 'sample',
  samples: 'sample',
  sample_scope: 'sample',
  样本: 'sample',
};

type RawRecord = Record<string, unknown>;

function asRecord(value: unknown): RawRecord | null {
  return value && typeof value === 'object' ? (value as RawRecord) : null;
}

function asString(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value : null;
}

function asStringArray(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === 'string')
    : [];
}

function normalizeDimension(value: unknown): CompatibilityDimension | null {
  const raw = asString(value)?.trim().toLowerCase();
  return raw ? (DIMENSION_ALIASES[raw] ?? null) : null;
}

function normalizeVerdict(value: unknown): CompatibilityVerdict | null {
  const raw = asString(value)?.trim().toLowerCase();
  return raw && VERDICTS.includes(raw as CompatibilityVerdict)
    ? (raw as CompatibilityVerdict)
    : null;
}

function dimensionRank(dimension: CompatibilityDimension): number {
  return COMPARABILITY_DIMENSIONS.indexOf(dimension);
}

/**
 * 把后端可能返回的几种可比性 metrics 形状归一化：
 * - P13 约定字段（dimension/user_value/paper_value/verdict/reason）
 * - 旧 CompatibilityItem 形状（无 key/value/unit）
 * 无法识别维度的条目跳过；缺失 verdict 按 unknown 处理，不默认放行。
 */
export function adaptComparabilityMetrics(raw: unknown): ComparabilityMetric[] {
  if (!Array.isArray(raw)) return [];

  const adapted: Array<{ metric: ComparabilityMetric; index: number }> = [];

  raw.forEach((value, index) => {
    const record = asRecord(value);
    if (!record) return;

    const dimension =
      normalizeDimension(record.dimension) ??
      normalizeDimension(record.name) ??
      normalizeDimension(record.key);
    if (!dimension) return;

    adapted.push({
      index,
      metric: {
        key: asString(record.key) ?? asString(record.name) ?? `${dimension}-${index}`,
        dimension,
        user_value: asString(record.user_value),
        paper_value: asString(record.paper_value),
        verdict: normalizeVerdict(record.verdict) ?? 'unknown',
        reason: asString(record.reason),
        evidence_ids: asStringArray(record.evidence_ids),
      },
    });
  });

  return adapted
    .sort(
      (a, b) =>
        dimensionRank(a.metric.dimension) - dimensionRank(b.metric.dimension) ||
        a.index - b.index,
    )
    .map((entry) => entry.metric);
}

export interface ComparabilityDimensionGroup {
  dimension: CompatibilityDimension;
  label: string;
  items: ComparabilityMetric[];
}

export function groupByDimension(
  items: ComparabilityMetric[],
): ComparabilityDimensionGroup[] {
  return COMPARABILITY_DIMENSIONS.map((dimension) => ({
    dimension,
    label: COMPARABILITY_DIMENSION_LABEL[dimension],
    items: items.filter((item) => item.dimension === dimension),
  })).filter((group) => group.items.length > 0);
}

export function isComparabilityLevel(value: unknown): value is CompatibilityLevel {
  return typeof value === 'string' && LEVELS.includes(value as CompatibilityLevel);
}

/**
 * 显式状态优先；缺失或非法时只按 verdict 推断：
 * 全为 match/convert 才判 comparable，其余一律 needs_confirmation。
 * not_comparable 必须由后端显式给出，前端不擅自推断。
 */
export function deriveComparabilityStatus(
  analysis_result: Pick<AnalysisResult, 'comparability_status' | 'metrics'> | null | undefined,
): CompatibilityLevel {
  if (isComparabilityLevel(analysis_result?.comparability_status)) {
    return analysis_result.comparability_status;
  }

  const items = adaptComparabilityMetrics(analysis_result?.metrics);
  if (items.length === 0) return 'needs_confirmation';
  return items.some((item) => item.verdict === 'unknown')
    ? 'needs_confirmation'
    : 'comparable';
}

export function countPendingConfirmations(items: ComparabilityMetric[]): number {
  return items.filter((item) => item.verdict === 'unknown').length;
}

export interface AdaptedComparabilityCheck extends ComparabilityMetric {
  status: string;
  status_label: string;
  item_label: string;
  impact: string | null;
  action: string | null;
  /** 后端认为需要用户确认或换算后才能合并。 */
  pending: boolean;
}

const PENDING_STATUSES = new Set([
  'conversion_required',
  'needs_confirmation',
  'not_reported',
]);

const CHECK_STATUS_LABELS: Record<string, string> = {
  match: '一致',
  conversion_required: '需确认换算',
  needs_confirmation: '待确认',
  mismatch: '不匹配',
  not_reported: '未报告',
};

function displayValue(value: unknown): string | null {
  const record = asRecord(value);
  if (!record) return null;
  const pieces: string[] = [];
  for (const key of ['value', 'raw_value', 'name', 'method', 'source_title']) {
    const raw = record[key];
    if (raw !== null && raw !== undefined && String(raw).trim()) {
      pieces.push(String(raw));
    }
  }
  if (record.unit) pieces.push(String(record.unit));
  return pieces.length > 0 ? pieces.join('；') : null;
}

function verdictOf(status: string): CompatibilityVerdict {
  if (status === 'match') return 'match';
  if (status === 'conversion_required') return 'convert';
  return 'unknown';
}

/**
 * 把后端 AnalysisResult.comparability_checks[] 归一化为组件可直接渲染的维度项。
 * 未知状态按 unknown 处理，绝不默认放行。
 */
export function adaptComparabilityChecks(raw: unknown): AdaptedComparabilityCheck[] {
  if (!Array.isArray(raw)) return [];

  const adapted: Array<{ item: AdaptedComparabilityCheck; index: number }> = [];
  (raw as RawComparabilityCheck[]).forEach((value, index) => {
    const record = asRecord(value);
    if (!record) return;
    const dimension = normalizeDimension(record.dimension);
    if (!dimension) return;
    const status = asString(record.status) ?? 'needs_confirmation';
    const reason =
      asString(record.difference) ??
      asString(record.impact) ??
      asString(record.status_label) ??
      null;
    adapted.push({
      index,
      item: {
        key: asString(record.check_id) ?? `check-${index}`,
        dimension,
        user_value: displayValue(record.left),
        paper_value: displayValue(record.right),
        verdict: verdictOf(status),
        reason,
        evidence_ids: asStringArray(record.evidence_ids),
        status,
        status_label:
          asString(record.status_label) ??
          CHECK_STATUS_LABELS[status] ??
          status,
        item_label: asString(record.item_label) ?? dimension,
        impact: asString(record.impact),
        action: asString(record.action),
        pending: PENDING_STATUSES.has(status) || status === 'mismatch',
      },
    });
  });

  return adapted
    .sort(
      (a, b) =>
        dimensionRank(a.item.dimension) - dimensionRank(b.item.dimension) ||
        a.index - b.index,
    )
    .map((entry) => entry.item);
}

/** 需要用户逐项确认的维度（去重）。 */
export function pendingConfirmationDimensions(
  items: AdaptedComparabilityCheck[],
): CompatibilityDimension[] {
  return COMPARABILITY_DIMENSIONS.filter((dimension) =>
    items.some(
      (item) =>
        item.dimension === dimension && PENDING_STATUSES.has(item.status),
    ),
  );
}