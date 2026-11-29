import { describe, expect, it } from 'vitest';
import { ApiCallError } from '@/lib/errors';
import {
  CSV_MAX_BYTES,
  CSV_MAX_COLUMNS,
  CSV_MAX_ROWS,
  countCsvColumns,
  csvErrorMessage,
  precheckCsv,
} from './csv-precheck';

function csvFile(content: string, name = 'demo.csv'): File {
  return new File([content], name, { type: 'text/csv' });
}

const meta = { request_id: 'test', server_time: '2026-11-20T00:00:00.000Z' };

describe('precheckCsv', () => {
  it('超过 10MB 直接拒绝', async () => {
    const file = new File([new Uint8Array(CSV_MAX_BYTES + 1)], 'big.csv', {
      type: 'text/csv',
    });
    const result = await precheckCsv(file);
    expect(result.code).toBe('CSV_TOO_LARGE');
    expect(result.message).toBe('文件超过 10MB 限制');
  });

  it('没有逗号/表头时拒绝', async () => {
    const result = await precheckCsv(csvFile('single_column\n1\n2\n'));
    expect(result.code).toBe('CSV_NO_HEADER');
  });

  it('列数超过 100 拒绝', async () => {
    const header = Array.from({ length: CSV_MAX_COLUMNS + 1 }, (_, i) => `c${i}`).join(',');
    const result = await precheckCsv(csvFile(`${header}\n${header}\n`));
    expect(result.code).toBe('CSV_TOO_MANY_COLUMNS');
  });

  it('数据行数超过 100,000 拒绝', async () => {
    const rows = Array.from({ length: CSV_MAX_ROWS + 1 }, () => '1,2').join('\n');
    const result = await precheckCsv(csvFile(`a,b\n${rows}\n`));
    expect(result.code).toBe('CSV_TOO_MANY_ROWS');
  });

  it('合法 CSV 返回行列数', async () => {
    const result = await precheckCsv(csvFile('a,b,c\n1,2,3\n4,5,6\n'));
    expect(result.ok).toBe(true);
    expect(result.column_count).toBe(3);
    expect(result.row_count).toBe(2);
  });

  it('引号内的逗号不计列', () => {
    expect(countCsvColumns('"a,b",c,d')).toBe(3);
    expect(countCsvColumns('a,"b,1",c')).toBe(3);
  });
});

describe('csvErrorMessage', () => {
  it('六个 CSV 错误码全部命中集中映射', () => {
    const cases: Array<[string, string]> = [
      ['CSV_TOO_LARGE', '文件超过 10MB 限制'],
      ['CSV_TOO_MANY_ROWS', '数据行数超过 100,000 行'],
      ['CSV_TOO_MANY_COLUMNS', '列数超过 100 列'],
      ['CSV_NO_HEADER', '未检测到表头行'],
      ['CSV_ENCODING_UNSUPPORTED', '无法识别文件编码，请另存为 UTF-8 CSV 后重试'],
      ['CSV_MIXED_TYPES', '某些列包含混合类型，请检查原始数据'],
    ];
    for (const [code, message] of cases) {
      const error = new ApiCallError(
        { code, message: 'backend message', retryable: false },
        meta,
      );
      expect(csvErrorMessage(error)).toBe(message);
    }
  });

  it('未命中回退到 error.message', () => {
    const error = new ApiCallError(
      { code: 'SOMETHING_NEW', message: '后端新错误', retryable: false },
      meta,
    );
    expect(csvErrorMessage(error)).toBe('后端新错误');
  });

  it('普通异常回退到 message', () => {
    expect(csvErrorMessage(new Error('网络中断'))).toBe('网络中断');
  });
});
