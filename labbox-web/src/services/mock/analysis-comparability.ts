import type { AnalysisMetric, CompatibilityItem } from '@/contracts/domain';
import { db } from './state';

export function compatibilityMetrics(
  items: CompatibilityItem[],
  evidence_ids: string[],
): AnalysisMetric[] {
  return items.map((item, index) => ({
    name: `comparability_${item.dimension}`,
    key: `${item.dimension}-${index}`,
    label: null,
    value: item.verdict,
    unit: null,
    dimension: item.dimension,
    user_value: item.user_value,
    paper_value: item.paper_value,
    verdict: item.verdict,
    reason: item.reason,
    evidence_ids,
  }));
}

export function hasPendingRequiredMappings(
  dataset_id: string,
  paper_ids: string[],
): boolean {
  const dataset = db.datasets.find((item) => item.id === dataset_id);
  if (!dataset) return false;
  const required = dataset.columns.filter(
    (column) => column.role !== 'identifier' && column.role !== 'other',
  );
  return required.some((column) => {
    const mapping = db.mappings.find(
      (item) =>
        item.dataset_id === dataset_id &&
        item.column_name === column.name &&
        paper_ids.includes(item.paper_id),
    );
    if (!mapping) return true;
    if (mapping.conversion_marked_incomparable) return false;
    return mapping.review_status !== 'confirmed';
  });
}