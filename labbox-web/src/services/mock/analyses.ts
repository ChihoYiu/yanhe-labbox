import type { AnalysisResult, CompatibilityLevel } from '@/contracts/domain';
import type { AnalysisService } from '@/services/types';
import { adaptComparabilityMetrics } from '@/lib/adapters/comparability';
import { db, settleDataset } from './state';
import { compatibilityMetrics, hasPendingRequiredMappings } from './analysis-comparability';
import { mockCall, mockFail, nextId } from './request';

export const mockAnalysisService: AnalysisService = {
  listAnalyses: (box_id, options) =>
    mockCall(() => {
      const box = db.boxes.find((item) => item.id === box_id);
      if (!box) return mockFail('NOT_FOUND', '未找到该课题盒子。');
      return db.analyses.filter(
        (analysis) => analysis.box_id === box_id && box.analysis_ids.includes(analysis.id),
      );
    }, options),

  getAnalysis: (analysis_id, options) =>
    mockCall(() => {
      const analysis = db.analyses.find((item) => item.id === analysis_id);
      if (!analysis) return mockFail('NOT_FOUND', '未找到该分析结果。');
      return analysis;
    }, options),

  get: (analysis_id, options) =>
    mockCall(() => {
      const analysis = db.analyses.find((item) => item.id === analysis_id);
      if (!analysis) return mockFail('NOT_FOUND', '未找到该分析结果。');
      return analysis;
    }, options),

  create: ({ box_id, analysis_type, dataset_id, paper_ids, compatibility_id }) =>
    mockCall(() => {
      const box = db.boxes.find((item) => item.id === box_id);
      if (!box) return mockFail('NOT_FOUND', '未找到该课题盒子。');
      const dataset = db.datasets.find((item) => item.id === dataset_id);
      if (!dataset) return mockFail('NOT_FOUND', '未找到该数据集。');
      settleDataset(dataset);
      if (
        dataset.processing_status === 'queued' ||
        dataset.processing_status === 'processing'
      ) {
        return mockFail('INTERNAL', '数据集仍在解析中，请等待 completed 后再检查。', true);
      }
      if (analysis_type !== 'comparability_check') {
        return mockFail('INTERNAL', 'Mock 当前只支持创建可比性检查。');
      }

      const compatibility = compatibility_id
        ? db.compatibility.find((item) => item.id === compatibility_id)
        : db.compatibility.find(
            (item) =>
              item.dataset_id === dataset_id &&
              paper_ids.every((paper_id) => item.paper_ids.includes(paper_id)),
          ) ?? db.compatibility.find((item) => item.dataset_id === dataset_id);
      if (!compatibility) {
        return mockFail('NOT_FOUND', '未找到该数据集的可比性结论，请先完成映射确认。');
      }

      const pending = hasPendingRequiredMappings(dataset_id, paper_ids);
      const status: CompatibilityLevel =
        compatibility.comparability_status === 'not_comparable'
          ? 'not_comparable'
          : pending
            ? 'needs_confirmation'
            : compatibility.comparability_status;
      const now = new Date().toISOString();
      const analysis: AnalysisResult = {
        id: nextId('ar'),
        schema_version: '1.0',
        box_id,
        title:
          status === 'not_comparable'
            ? '可比性检查：条件不一致'
            : status === 'needs_confirmation'
              ? '可比性检查：有待确认项'
              : '可比性检查：可以合并',
        analysis_type: 'comparability_check',
        dataset_ids: [dataset_id],
        paper_ids,
        experiment_info_ids: [],
        variable_mappings: db.mappings.filter(
          (mapping) =>
            mapping.dataset_id === dataset_id && paper_ids.includes(mapping.paper_id),
        ),
        comparability_status: status,
        method: '五维可比性检查（含义 / 单位 / 条件 / 方法 / 样本）',
        summary:
          status === 'needs_confirmation'
            ? '部分维度还没有用户确认，确认前不进入合并拟合。'
            : compatibility.summary,
        metrics: compatibilityMetrics(compatibility.items, []),
        charts: [],
        limitations:
          status === 'not_comparable'
            ? ['不可比不阻断保存与查看；可改用分开分析。']
            : ['样本规模差异需要在结论里注明。'],
        evidence_ids: [],
        processing_status: 'completed',
        warnings: [],
        error: null,
        created_at: now,
      };

      // 只有 saveToBox 才写入盒子的分析记录，避免未保存结果出现在资料树。
      db.analyses.push(analysis);
      return analysis;
    }),

  confirmComparability: (analysis_id, { confirmed_dimensions }) =>
    mockCall(() => {
      const analysis = db.analyses.find((item) => item.id === analysis_id);
      if (!analysis) return mockFail('NOT_FOUND', '未找到该分析结果。');
      if (analysis.analysis_type !== 'comparability_check') {
        return mockFail('INTERNAL', '该分析不是可比性检查。');
      }
      const unknown = Array.from(
        new Set(
          adaptComparabilityMetrics(analysis.metrics)
            .filter((item) => item.verdict === 'unknown')
            .map((item) => item.dimension),
        ),
      );
      const missing = unknown.filter(
        (dimension) => !confirmed_dimensions.includes(dimension),
      );
      if (missing.length > 0) {
        return mockFail(
          'INCOMPATIBLE_DATA',
          '还有未确认的可比性维度，不能进入合并拟合。',
          false,
        );
      }
      analysis.comparability_status = 'comparable';
      analysis.summary = '用户已确认待定维度；可以在限制说明中保留原始依据。';
      return analysis;
    }),

  saveToBox: (analysis_id) =>
    mockCall(() => {
      const analysis = db.analyses.find((item) => item.id === analysis_id);
      if (!analysis) return mockFail('NOT_FOUND', '未找到该分析结果。');
      const box = db.boxes.find((item) => item.id === analysis.box_id);
      if (!box) return mockFail('NOT_FOUND', '未找到该课题盒子。');
      if (!box.analysis_ids.includes(analysis.id)) {
        box.analysis_ids.push(analysis.id);
        box.updated_at = new Date().toISOString();
      }
      return analysis;
    }),

  generate: ({ box_id, dataset_id, compatibility_id }) =>
    mockCall(() => {
      const box = db.boxes.find((item) => item.id === box_id);
      if (!box) return mockFail('NOT_FOUND', '未找到该课题盒子。');

      const dataset = db.datasets.find((item) => item.id === dataset_id);
      if (!dataset) return mockFail('NOT_FOUND', '未找到该数据集。');
      settleDataset(dataset);
      if (
        dataset.processing_status === 'queued' ||
        dataset.processing_status === 'processing'
      ) {
        return mockFail('INTERNAL', '数据集仍在解析中，请等待 completed 后再生成分析。', true);
      }

      const compatibility = db.compatibility.find((item) => item.id === compatibility_id);
      if (!compatibility) return mockFail('NOT_FOUND', '未找到该可比性结论，请重新检查。');

      if (compatibility.comparability_status === 'not_comparable') {
        return mockFail(
          'INCOMPATIBLE_DATA',
          '数据条件不一致，不能合并拟合。请改为分开分析，或补充同条件实验后再试。',
          false,
        );
      }
      if (compatibility.comparability_status === 'needs_confirmation') {
        return mockFail(
          'INCOMPATIBLE_DATA',
          '单位或条件需要先确认，暂时无法合并。请确认变量映射与单位后再生成分析。',
          false,
        );
      }

      const template = db.analyses.find((item) => item.analysis_type === 'curve_fit');
      const now = new Date().toISOString();
      const analysis: AnalysisResult = template
        ? {
            ...structuredClone(template),
            id: nextId('ar'),
            box_id,
            dataset_ids: [dataset_id],
            variable_mappings: db.mappings.filter((mapping) => mapping.dataset_id === dataset_id),
            created_at: now,
          }
        : {
            id: nextId('ar'),
            schema_version: '1.0',
            box_id,
            title: '合并数据拟合（Mock）',
            analysis_type: 'curve_fit',
            dataset_ids: [dataset_id],
            paper_ids: [],
            experiment_info_ids: [],
            variable_mappings: db.mappings.filter((mapping) => mapping.dataset_id === dataset_id),
            comparability_status: compatibility.comparability_status,
            method: '合并数据线性拟合（Mock）',
            summary: 'Mock 生成的拟合结果；真实计算由成员 B 返回。',
            metrics: [
              { name: 'n', label: '样本数', value: dataset.row_count, unit: null },
              { name: 'r2', label: 'R²', value: 0.78, unit: null },
              { name: 'slope', label: '斜率', value: 30.2, unit: null },
              { name: 'intercept', label: '截距', value: -141.6, unit: null },
            ],
            charts: [
              {
                kind: 'scatter',
                title: '初始 PCE 与 T80 寿命',
                x_label: '初始 PCE',
                y_label: 'T80 寿命',
                x_unit: '%',
                y_unit: 'h',
                series: [
                  {
                    key: 'device',
                    label: '器件数据',
                    points: dataset.preview_rows
                      .map((row) => ({
                        x: Number(row.pce_pct ?? 0),
                        y: Number(row.t80_h ?? 0),
                      }))
                      .filter((point) => point.x > 0 && point.y > 0),
                  },
                ],
                note: 'Mock 生成的通用拟合图。',
              },
            ],
            limitations: ['Mock 仅用于联调；真实拟合由成员 B 返回。'],
            evidence_ids: [],
            processing_status: 'completed',
            created_at: now,
          };

      db.analyses.push(analysis);
      box.analysis_ids.push(analysis.id);
      box.updated_at = now;
      return analysis;
    }),

  renameAnalysis: (analysis_id, { title }) =>
    mockCall(() => {
      const analysis = db.analyses.find((item) => item.id === analysis_id);
      if (!analysis) return mockFail('NOT_FOUND', '未找到该分析结果。');
      const trimmed = title.trim();
      if (!trimmed) return mockFail('INTERNAL', '分析记录名称不能为空。');
      analysis.title = trimmed;
      const box = db.boxes.find((item) => item.id === analysis.box_id);
      if (box) box.updated_at = new Date().toISOString();
      return analysis;
    }),

  removeAnalysis: (analysis_id) =>
    mockCall(() => {
      const index = db.analyses.findIndex((item) => item.id === analysis_id);
      if (index < 0) return mockFail('NOT_FOUND', '未找到该分析结果。');
      const [analysis] = db.analyses.splice(index, 1);
      const box = db.boxes.find((item) => item.id === analysis.box_id);
      if (box) {
        box.analysis_ids = box.analysis_ids.filter((id) => id !== analysis_id);
        box.updated_at = new Date().toISOString();
      }
      return null;
    }),
};
