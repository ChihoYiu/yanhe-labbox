import type {
  CompatibilityResult,
  Dataset,
  StandardVariableOption,
  VariableMapping,
} from '@/contracts/domain';
import type { DatasetService } from '@/services/types';
import { STANDARD_VARIABLES } from '@/lib/standard-variables';
import {
  db,
  scheduleDataset,
  settleDataset,
} from './state';
import { mockCall, mockFail, nextId } from './request';

function findDataset(dataset_id: string): Dataset | undefined {
  const dataset = db.datasets.find((item) => item.id === dataset_id);
  return dataset ? settleDataset(dataset) : undefined;
}

function buildFallbackCompatibility(
  box_id: string,
  dataset_id: string,
  paper_ids: string[],
  dataset: Dataset,
): CompatibilityResult {
  return {
    id: nextId('compat'),
    schema_version: '1.0',
    box_id,
    dataset_id,
    paper_ids,
    comparability_status: 'needs_confirmation',
    items: [
      {
        dimension: 'condition',
        user_value:
          typeof dataset.summary === 'string'
            ? dataset.summary
            : (dataset.summary_text ?? '数据已接收'),
        paper_value: '文献条件尚未结构化提取',
        verdict: 'unknown',
        reason: 'Mock 只能确认这是新上传的数据集；请先补齐条件字段再判断可比性。',
      },
    ],
    summary: '数据已接收，但条件信息不足，暂不能判定可比性。',
    created_at: new Date().toISOString(),
  };
}

export const mockDatasetService: DatasetService = {
  listDatasets: (box_id, options) =>
    mockCall(
      () => db.datasets.filter((dataset) => dataset.box_id === box_id).map(settleDataset),
      options,
    ),
  listStandardVariables: (_box_id, options) =>
    mockCall<StandardVariableOption[]>(
      () =>
        STANDARD_VARIABLES.map((item) => ({
          name: item.name,
          label: item.label,
          unit: item.unit,
        })),
      options,
    ),

  getDataset: (dataset_id, options) =>
    mockCall(() => {
      const dataset = findDataset(dataset_id);
      if (!dataset) return mockFail('NOT_FOUND', '未找到该数据集，可能已被删除。');
      return dataset;
    }, options),

  listVariableMappings: (dataset_id, options) =>
    mockCall(() => {
      const dataset = findDataset(dataset_id);
      if (!dataset) return mockFail('NOT_FOUND', '未找到该数据集。');
      return db.mappings.filter((mapping) => mapping.dataset_id === dataset_id);
    }, options),

  updateVariableMapping: (mappingId, { review_status }) =>
    mockCall(() => {
      const mapping = db.mappings.find((item) => item.id === mappingId);
      if (!mapping) return mockFail('NOT_FOUND', '未找到该变量映射。');
      mapping.review_status = review_status;
      return mapping;
    }),

  saveMapping: ({ id, ...input }) =>
    mockCall(() => {
      const dataset = db.datasets.find((item) => item.id === input.dataset_id);
      if (!dataset) return mockFail('NOT_FOUND', '未找到该数据集。');
      const box = db.boxes.find((item) => item.id === input.box_id);
      if (!box) return mockFail('NOT_FOUND', '未找到该课题盒子。');
      const column = dataset.columns.find((item) => item.name === input.column_name);
      if (!column) return mockFail('NOT_FOUND', '数据集中没有这一列。');
      const paper = db.papers.find((item) => item.id === input.paper_id);
      if (!paper) return mockFail('NOT_FOUND', '未找到用于对比的论文。');
      if (!input.standard_name.trim()) {
        return mockFail('INTERNAL', '标准变量不能为空。');
      }

      const operator = input.conversion_operator ?? null;
      const factor = input.conversion_factor ?? null;
      if (input.conversion_marked_incomparable && operator) {
        return mockFail('INTERNAL', '不可比标记与换算方式不能同时设置。');
      }
      if (operator && (factor === null || !Number.isFinite(factor))) {
        return mockFail('INTERNAL', '请填写有效的换算系数。');
      }
      if (!operator && factor !== null) {
        return mockFail('INTERNAL', '请选择换算方式（add / multiply）。');
      }

      const existing = id
        ? db.mappings.find((item) => item.id === id)
        : db.mappings.find(
            (item) =>
              item.dataset_id === input.dataset_id &&
              item.column_name === input.column_name,
          );
      if (id && !existing) {
        return mockFail('NOT_FOUND', '未找到要更新的变量映射。');
      }
      if (existing && existing.dataset_id !== input.dataset_id) {
        return mockFail('INTERNAL', '映射与数据集不匹配。');
      }

      const mapping: VariableMapping = {
        id: existing?.id ?? nextId('vm'),
        ...input,
        standard_name: input.standard_name.trim(),
        paper_variable_name: input.paper_variable_name.trim(),
        confidence: input.confidence ?? existing?.confidence ?? 0,
        review_status: input.review_status,
        conversion_factor: factor,
        conversion_operator: operator,
        conversion_confirmed_by_user: input.conversion_confirmed_by_user ?? false,
        conversion_marked_incomparable: input.conversion_marked_incomparable ?? false,
      };

      if (existing) {
        Object.assign(existing, mapping);
      } else {
        db.mappings.push(mapping);
      }
      box.updated_at = new Date().toISOString();
      dataset.updated_at = new Date().toISOString();
      return existing ?? mapping;
    }),

  createDataset: (box_id, { file_id, file_name, name }) =>
    mockCall(() => {
      const box = db.boxes.find((item) => item.id === box_id);
      if (!box) return mockFail('NOT_FOUND', '未找到该课题盒子。');
      if (!file_id.trim()) return mockFail('INTERNAL', '缺少文件标识，请重新上传。');

      const now = new Date().toISOString();
      const trimmedName = file_name.trim() || '未命名数据.csv';
      const isFailed = /__failed/i.test(trimmedName);
      const isPartial = /__partial/i.test(trimmedName);
      const dataset: Dataset = {
        id: nextId('ds'),
        schema_version: '1.0',
        box_id,
        name: (name?.trim() || trimmedName.replace(/\.[^.]+$/, '')) || '未命名数据集',
        file_name: trimmedName,
        file_size_bytes: 0,
        format: 'csv',
        encoding: null,
        delimiter: ',',
        row_count: null,
        column_count: null,
        columns: [],
        preview_rows: [],
        data_ref: null,
        processing_status: 'queued',
        warnings: [],
        error: null,
        summary: '文件已接收，Mock 环境正在模拟解析。',
        created_at: now,
        updated_at: now,
      };
      db.datasets.push(dataset);
      box.dataset_ids.push(dataset.id);
      box.updated_at = now;

      scheduleDataset(
        dataset.id,
        isFailed
          ? {
              processing_status: 'failed',
              error: {
                code: 'CSV_MIXED_TYPES',
                message: 'Mock 解析失败：检测到混合类型列。请检查原始数据。',
                details: null,
                retryable: false,
              },
              warnings: ['Mock 解析失败：检测到混合类型列。'],
              updated_at: new Date().toISOString(),
            }
          : isPartial
            ? {
                processing_status: 'partial',
                warnings: ['部分列类型未确认，建议人工核对字段。'],
                summary: 'Mock 部分解析完成：已识别字段，但存在不确定列。',
                updated_at: new Date().toISOString(),
              }
            : {
                processing_status: 'completed',
                summary:
                  'Mock 解析完成：真实后端会在这里写入列类型、缺失率与预览行，前端拿到 completed 后再展示映射。',
                updated_at: new Date().toISOString(),
              },
        1_600,
      );

      return dataset;
    }),

  checkCompatibility: ({ box_id, dataset_id, paper_ids }) =>
    mockCall(() => {
      const dataset = findDataset(dataset_id);
      if (!dataset) return mockFail('NOT_FOUND', '未找到该数据集。');
      if (dataset.processing_status === 'queued' || dataset.processing_status === 'processing') {
        return mockFail('INTERNAL', '数据集仍在解析中，请等待状态变为 completed 后再检查。', true);
      }

      const missing = paper_ids.filter(
        (paper_id) => !db.papers.some((paper) => paper.id === paper_id),
      );
      if (missing.length > 0) {
        return mockFail('NOT_FOUND', `有 ${missing.length} 篇论文不存在，无法检查可比性。`);
      }

      const seeded = db.compatibility.find(
        (result) =>
          result.dataset_id === dataset_id &&
          result.comparability_status !== 'needs_confirmation',
      );

      if (seeded) {
        const result: CompatibilityResult = {
          ...structuredClone(seeded),
          id: nextId('compat'),
          box_id,
          paper_ids,
          created_at: new Date().toISOString(),
        };
        db.compatibility.push(result);
        return result;
      }

      const fallback = buildFallbackCompatibility(box_id, dataset_id, paper_ids, dataset);
      db.compatibility.push(fallback);
      return fallback;
    }),

  getCompatibility: (compatibility_id, options) =>
    mockCall(() => {
      const result = db.compatibility.find((item) => item.id === compatibility_id);
      if (!result) return mockFail('NOT_FOUND', '未找到该可比性结论。');
      return result;
    }, options),

  renameDataset: (dataset_id, { file_name }) =>
    mockCall(() => {
      const dataset = findDataset(dataset_id);
      if (!dataset) return mockFail('NOT_FOUND', '未找到该数据集，可能已被删除。');
      const trimmed = file_name.trim();
      if (!trimmed) return mockFail('INTERNAL', '数据集文件名不能为空。');
      dataset.file_name = trimmed;
      dataset.name = trimmed.replace(/\.[^.]+$/, '');
      dataset.updated_at = new Date().toISOString();
      const box = db.boxes.find((item) => item.id === dataset.box_id);
      if (box) box.updated_at = new Date().toISOString();
      return dataset;
    }),

  removeDataset: (dataset_id) =>
    mockCall(() => {
      const index = db.datasets.findIndex((item) => item.id === dataset_id);
      if (index < 0) return mockFail('NOT_FOUND', '未找到该数据集，可能已被删除。');
      const [dataset] = db.datasets.splice(index, 1);

      const dependentAnalyses = db.analyses
        .filter((analysis) => analysis.dataset_ids.includes(dataset_id))
        .map((analysis) => analysis.id);
      db.mappings = db.mappings.filter((item) => item.dataset_id !== dataset_id);
      db.compatibility = db.compatibility.filter(
        (item) => item.dataset_id !== dataset_id,
      );
      db.analyses = db.analyses.filter((item) => !item.dataset_ids.includes(dataset_id));

      const box = db.boxes.find((item) => item.id === dataset.box_id);
      if (box) {
        box.dataset_ids = box.dataset_ids.filter((id) => id !== dataset_id);
        box.analysis_ids = box.analysis_ids.filter(
          (id) => !dependentAnalyses.includes(id),
        );
        box.updated_at = new Date().toISOString();
      }
      return null;
    }),
};
