import { describe, expect, it } from 'vitest';
import {
  adaptComparabilityMetrics,
  countPendingConfirmations,
  deriveComparabilityStatus,
  groupByDimension,
} from './comparability';

describe('adaptComparabilityMetrics', () => {
  it('归一化 P13 扩展 metrics，并按维度顺序排列', () => {
    const items = adaptComparabilityMetrics([
      {
        name: 'comparability_sample',
        dimension: 'sample',
        user_value: '18 个样品',
        paper_value: '12 个器件',
        verdict: 'unknown',
        reason: '样本规模不同',
        evidence_ids: ['ev-2', 3],
      },
      {
        name: 'comparability_meaning',
        dimension: 'meaning',
        user_value: 'T80 寿命',
        paper_value: 'T80 lifetime',
        verdict: 'match',
        reason: '定义一致',
      },
      { name: 'unit', dimension: 'unit', user_value: 'h', paper_value: 'h', verdict: 'match' },
    ]);

    expect(items.map((item) => item.dimension)).toEqual(['meaning', 'unit', 'sample']);
    expect(items[2]).toMatchObject({
      user_value: '18 个样品',
      paper_value: '12 个器件',
      verdict: 'unknown',
      evidence_ids: ['ev-2'],
    });
  });

  it('兼容旧 CompatibilityItem 形状（无 key/value/unit）', () => {
    const items = adaptComparabilityMetrics([
      {
        dimension: 'condition',
        user_value: '60% RH / 25 °C',
        paper_value: '60% RH / 25 °C',
        verdict: 'match',
        reason: '条件一致',
      },
    ]);

    expect(items).toHaveLength(1);
    expect(items[0]).toMatchObject({
      key: 'condition-0',
      dimension: 'condition',
      verdict: 'match',
      evidence_ids: [],
    });
  });

  it('跳过无法识别的维度，未知 verdict 降级为 unknown，空值保留 null', () => {
    const items = adaptComparabilityMetrics([
      { dimension: 'unknown-dimension', user_value: 'a' },
      { dimension: 'method', user_value: null, paper_value: '湿热老化', verdict: 'maybe' },
      null,
      'not-an-object',
    ]);

    expect(items).toHaveLength(1);
    expect(items[0]).toMatchObject({
      dimension: 'method',
      user_value: null,
      paper_value: '湿热老化',
      verdict: 'unknown',
      reason: null,
    });
  });

  it('非数组输入返回空数组', () => {
    expect(adaptComparabilityMetrics(null)).toEqual([]);
    expect(adaptComparabilityMetrics({ dimension: 'unit' })).toEqual([]);
  });
});

describe('groupByDimension', () => {
  it('按含义→单位→条件→方法→样本分组，保留组内顺序', () => {
    const items = adaptComparabilityMetrics([
      { dimension: 'unit', user_value: 'h', paper_value: 'h', verdict: 'match' },
      { dimension: 'meaning', user_value: 'a', paper_value: 'b', verdict: 'match' },
      { dimension: 'unit', user_value: 'd', paper_value: 'd', verdict: 'convert' },
    ]);
    const groups = groupByDimension(items);

    expect(groups.map((group) => group.dimension)).toEqual(['meaning', 'unit']);
    expect(groups[1].items).toHaveLength(2);
    expect(groups[1].label).toBe('单位');
  });

  it('空输入返回空数组', () => {
    expect(groupByDimension([])).toEqual([]);
  });
});

describe('deriveComparabilityStatus', () => {
  it('显式合法状态优先', () => {
    expect(
      deriveComparabilityStatus({
        comparability_status: 'not_comparable',
        metrics: [],
      }),
    ).toBe('not_comparable');
  });

  it('缺失状态时全为 match/convert 才判 comparable', () => {
    expect(
      deriveComparabilityStatus({
        comparability_status: null,
        metrics: [
          { name: 'unit', label: null, value: 'convert', unit: null, dimension: 'unit', verdict: 'convert' },
        ],
      }),
    ).toBe('comparable');
    expect(
      deriveComparabilityStatus({
        comparability_status: null,
        metrics: [
          { name: 'unit', label: null, value: 'unknown', unit: null, dimension: 'unit', verdict: 'unknown' },
        ],
      }),
    ).toBe('needs_confirmation');
  });

  it('缺失状态且无有效 metrics 时不放行', () => {
    expect(
      deriveComparabilityStatus({ comparability_status: null, metrics: [] }),
    ).toBe('needs_confirmation');
    expect(deriveComparabilityStatus(null)).toBe('needs_confirmation');
  });
});

describe('countPendingConfirmations', () => {
  it('只统计 unknown 维度', () => {
    const items = adaptComparabilityMetrics([
      { dimension: 'meaning', verdict: 'match' },
      { dimension: 'condition', verdict: 'unknown' },
      { dimension: 'sample', verdict: 'unknown' },
    ]);
    expect(countPendingConfirmations(items)).toBe(2);
    expect(countPendingConfirmations([])).toBe(0);
  });
});