import { afterAll, beforeEach, describe, expect, it } from 'vitest';
import { configureMock, resetMockConfig, resetMockDb } from '@/services/mock';
import { mockDatasetService } from './datasets';

function baseInput(overrides: Record<string, unknown> = {}) {
  return {
    box_id: 'box-perovskite',
    dataset_id: 'ds-mismatch',
    column_name: 'humidity_pct',
    standard_name: 'relative_humidity',
    dataset_unit: '%',
    paper_variable_name: 'relative humidity',
    paper_unit: '%',
    paper_id: 'paper-additive',
    review_status: 'pending' as const,
    ...overrides,
  };
}

async function list(dataset_id = 'ds-mismatch') {
  const result = await mockDatasetService.listVariableMappings(dataset_id);
  if (!result.ok) throw new Error(result.error.message);
  return result.data;
}

describe('mockDatasetService.saveMapping', () => {
  beforeEach(() => {
    resetMockDb();
    configureMock({ minDelayMs: 0, maxDelayMs: 0, failureRate: 0 });
  });

  it('新建映射并持久化四件套字段', async () => {
    const result = await mockDatasetService.saveMapping({
      ...baseInput(),
      conversion_factor: 273.15,
      conversion_operator: 'add',
      conversion_confirmed_by_user: true,
      conversion_marked_incomparable: false,
    });

    expect(result.ok).toBe(true);
    if (!result.ok) return;
    expect(result.data.id).toMatch(/^vm-/);
    expect(result.data.conversion_operator).toBe('add');
    expect(result.data.conversion_factor).toBe(273.15);
    expect(result.data.conversion_confirmed_by_user).toBe(true);

    const mappings = await list();
    expect(mappings.filter((item) => item.column_name === 'humidity_pct')).toHaveLength(1);
  });

  it('同 dataset + column 再次保存按 upsert 更新，不重复插入', async () => {
    const first = await mockDatasetService.saveMapping(baseInput());
    const second = await mockDatasetService.saveMapping(
      baseInput({ standard_name: 'RH', review_status: 'confirmed' }),
    );
    expect(first.ok && second.ok).toBe(true);
    if (!first.ok || !second.ok) return;
    expect(second.data.id).toBe(first.data.id);
    expect(second.data.standard_name).toBe('RH');
    expect(second.data.review_status).toBe('confirmed');

    const mappings = await list();
    expect(mappings.filter((item) => item.column_name === 'humidity_pct')).toHaveLength(1);
  });

  it('带 id 更新已有映射并保留 id/confidence', async () => {
    const before = await list('ds-comparable');
    const target = before.find((item) => item.id === 'vm-temp');
    expect(target).toBeDefined();

    const result = await mockDatasetService.saveMapping({
      ...baseInput({
        dataset_id: 'ds-comparable',
        column_name: 'temperature_c',
        standard_name: 'temperature',
        paper_id: 'paper-moisture',
        review_status: 'confirmed',
        conversion_factor: 273.15,
        conversion_operator: 'add',
        conversion_confirmed_by_user: true,
      }),
      id: 'vm-temp',
    });

    expect(result.ok).toBe(true);
    if (!result.ok) return;
    expect(result.data.id).toBe('vm-temp');
    expect(result.data.confidence).toBe(target?.confidence);
    expect(result.data.review_status).toBe('confirmed');
    expect(result.data.conversion_operator).toBe('add');
  });

  it('不可比与换算互斥', async () => {
    const result = await mockDatasetService.saveMapping({
      ...baseInput(),
      conversion_marked_incomparable: true,
      conversion_operator: 'multiply',
      conversion_factor: 0.001,
    });
    expect(result.ok).toBe(false);
    if (result.ok) return;
    expect(result.error.message).toContain('不能同时设置');
  });

  it('缺少论文时拒绝保存', async () => {
    const result = await mockDatasetService.saveMapping(
      baseInput({ paper_id: 'paper-missing' }),
    );
    expect(result.ok).toBe(false);
    if (result.ok) return;
    expect(result.error.code).toBe('NOT_FOUND');
  });

  it('未提供换算字段时归一化为 null/false', async () => {
    const result = await mockDatasetService.saveMapping(baseInput());
    expect(result.ok).toBe(true);
    if (!result.ok) return;
    expect(result.data.conversion_factor).toBeNull();
    expect(result.data.conversion_operator).toBeNull();
    expect(result.data.conversion_confirmed_by_user).toBe(false);
    expect(result.data.conversion_marked_incomparable).toBe(false);
  });

  afterAll(() => resetMockConfig());
});
