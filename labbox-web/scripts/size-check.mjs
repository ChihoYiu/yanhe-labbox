import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { gzipSync } from 'node:zlib';

const ASSETS = join(process.cwd(), 'dist', 'assets');
const KB = 1024;
const ENTRY_BUDGET = 200 * KB;
const CHUNK_BUDGET = 300 * KB;
const CSS_BUDGET = 60 * KB;

const files = readdirSync(ASSETS)
  .filter((name) => name.endsWith('.js') || name.endsWith('.css'))
  .map((name) => {
    const path = join(ASSETS, name);
    return {
      name,
      raw: statSync(path).size,
      gzip: gzipSync(readFileSync(path)).length,
    };
  });

const failures = [];

for (const file of files) {
  const label = `${file.name} gzip ${(file.gzip / KB).toFixed(1)} KB`;
  if (file.name.startsWith('index-') && file.name.endsWith('.js') && file.gzip > ENTRY_BUDGET) {
    failures.push(`${label} 超过首屏预算 200 KB`);
  }
  if (file.name.endsWith('.js') && file.gzip > CHUNK_BUDGET) {
    failures.push(`${label} 超过单 chunk 预算 300 KB`);
  }
  if (file.name.endsWith('.css') && file.gzip > CSS_BUDGET) {
    failures.push(`${label} 超过 CSS 预算 60 KB`);
  }
}

const entry = files.find((file) => file.name.startsWith('index-') && file.name.endsWith('.js'));
const totalJs = files
  .filter((file) => file.name.endsWith('.js'))
  .reduce((sum, file) => sum + file.gzip, 0);

console.log(
  `首屏入口：${entry ? `${(entry.gzip / KB).toFixed(1)} KB gzip` : '未找到 index-*.js'}`,
);
console.log(`JS 合计（含懒加载）：${(totalJs / KB).toFixed(1)} KB gzip`);
console.log(`资源数：${files.length}`);

if (failures.length > 0) {
  console.error('\n预算超限：');
  failures.forEach((failure) => console.error(`  · ${failure}`));
  process.exit(1);
}

console.log('\n预算检查通过。');
