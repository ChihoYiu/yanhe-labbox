import { ApiCallError } from '@/lib/errors';
import { getErrorMessage } from '@/lib/copy/error-codes';

export const CSV_MAX_BYTES = 10 * 1024 * 1024;
export const CSV_MAX_ROWS = 100_000;
export const CSV_MAX_COLUMNS = 100;

export type CsvPrecheckCode =
  | 'CSV_TOO_LARGE'
  | 'CSV_TOO_MANY_ROWS'
  | 'CSV_TOO_MANY_COLUMNS'
  | 'CSV_NO_HEADER';

export interface CsvPrecheckResult {
  ok: boolean;
  code?: CsvPrecheckCode;
  message?: string;
  row_count?: number;
  column_count?: number;
}

export function countCsvColumns(headerLine: string): number {
  let columns = 1;
  let quoted = false;
  for (let index = 0; index < headerLine.length; index += 1) {
    const char = headerLine[index];
    if (char === '"') {
      if (quoted && headerLine[index + 1] === '"') {
        index += 1;
      } else {
        quoted = !quoted;
      }
    } else if (char === ',' && !quoted) {
      columns += 1;
    }
  }
  return columns;
}

function fail(
  code: CsvPrecheckCode,
  message = getErrorMessage(code),
): CsvPrecheckResult {
  return { ok: false, code, message };
}

export async function precheckCsv(file: File): Promise<CsvPrecheckResult> {
  if (file.size > CSV_MAX_BYTES) {
    return fail('CSV_TOO_LARGE');
  }

  let text = '';
  try {
    text = await file.text();
  } catch {
    return fail('CSV_NO_HEADER', '文件内容无法读取，请重新选择。');
  }

  const lines = text.split(/\r?\n/);
  const headerIndex = lines.findIndex((line) => line.trim().length > 0);
  if (headerIndex < 0) {
    return fail('CSV_NO_HEADER');
  }

  const header = lines[headerIndex];
  const columnCount = countCsvColumns(header);
  if (!header.includes(',') || columnCount < 2) {
    return fail('CSV_NO_HEADER');
  }
  if (columnCount > CSV_MAX_COLUMNS) {
    return fail('CSV_TOO_MANY_COLUMNS');
  }

  const rowCount = lines
    .slice(headerIndex + 1)
    .filter((line) => line.trim().length > 0).length;
  if (rowCount > CSV_MAX_ROWS) {
    return fail('CSV_TOO_MANY_ROWS');
  }

  return { ok: true, row_count: rowCount, column_count: columnCount };
}

export function csvErrorMessage(error: unknown): string {
  if (error instanceof ApiCallError) {
    return getErrorMessage(error.code, error.message);
  }
  if (error instanceof Error && error.message) return error.message;
  return '上传或解析失败，请稍后重试。';
}
