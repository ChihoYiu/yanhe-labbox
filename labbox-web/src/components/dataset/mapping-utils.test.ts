import { describe, expect, it } from 'vitest';
import type { DatasetColumn, VariableMapping } from '@/contracts/domain';
import {
  countPendingRequired,
  extractConversion,
  hasConfirmedMapping,
  isRequiredMapping,
} from './mapping-utils';

function column(name: string, role: DatasetColumn['role']): DatasetColumn {
  return {
    name,
    display_name: name,
    data_type: 'number',
    unit: null,
    role,
    missing_count: 0,
    review_status: 'pending',
  };
}

function mapping(overrides: Partial<VariableMapping> = {}): VariableMapping {
  return {
    id: 'vm-1',
    box_id: 'box-1',
    dataset_id: 'ds-1',
    column_name: 't80_h',
    standard_name: 'T80',
    dataset_unit: 'h',
    paper_variable_name: 'T80 lifetime',
    paper_unit: 'h',
    paper_id: 'paper-1',
    confidence: 0.9,
    review_status: 'confirmed',
    ...overrides,
  };
}

describe('extractConversion', () => {
  it('字段缺失时降级为 null/false', () => {
    expect(extractConversion(mapping())).toEqual({
      factor: null,
      operator: null,
      confirmed: false,
      markedIncomparable: false,
    });
  });

  it('部分字段存在', () => {
    expect(extractConversion(mapping({ conversion_factor: 273.15 }))).toEqual({
      factor: 273.15,
      operator: null,
      confirmed: false,
      markedIncomparable: false,
    });
  });

  it('完整四件套', () => {
    expect(
      extractConversion(
        mapping({
          conversion_factor: 0.001,
          conversion_operator: 'multiply',
          conversion_confirmed_by_user: true,
          conversion_marked_incomparable: false,
        }),
      ),
    ).toEqual({
      factor: 0.001,
      operator: 'multiply',
      confirmed: true,
      markedIncomparable: false,
    });
  });
});

describe('hasConfirmedMapping', () => {
  it('confirmed 为 true，needs_review 不为 true', () => {
    expect(hasConfirmedMapping(mapping())).toBe(true);
    expect(hasConfirmedMapping(mapping({ review_status: 'needs_review' }))).toBe(false);
    expect(hasConfirmedMapping(undefined)).toBe(false);
  });

  it('标记不可比后不再要求 confirmed', () => {
    expect(
      hasConfirmedMapping(
        mapping({ review_status: 'pending', conversion_marked_incomparable: true }),
      ),
    ).toBe(true);
  });
});

describe('isRequiredMapping / countPendingRequired', () => {
  it('identifier 与 other 不要求映射', () => {
    expect(isRequiredMapping(column('id', 'identifier'))).toBe(false);
    expect(isRequiredMapping(column('memo', 'other'))).toBe(false);
    expect(isRequiredMapping(column('t80', 'dependent'))).toBe(true);
    expect(isRequiredMapping(column('humidity', 'condition'))).toBe(true);
  });

  it('计数只统计必需且未确认的列', () => {
    const columns = [
      column('sample_id', 'identifier'),
      column('t80_h', 'dependent'),
      column('pce_pct', 'dependent'),
      column('humidity_pct', 'condition'),
    ];
    const mappings = [
      mapping({ column_name: 't80_h', review_status: 'confirmed' }),
      mapping({ column_name: 'pce_pct', review_status: 'needs_review' }),
    ];
    expect(countPendingRequired(columns, mappings)).toBe(2);
  });

  it('空输入返回 0', () => {
    expect(countPendingRequired([], [])).toBe(0);
  });
});
