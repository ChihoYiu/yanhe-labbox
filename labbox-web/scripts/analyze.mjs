import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { gzipSync } from 'node:zlib';

const ASSETS = join(process.cwd(), 'dist', 'assets');
const KB = 1024;

function gzipSize(file) {
  return gzipSync(readFileSync(file)).length;
}

const files = readdirSync(ASSETS)
  .filter((name) => name.endsWith('.js') || name.endsWith('.css'))
  .map((name) => {
    const path = join(ASSETS, name);
    return {
      name,
      raw: statSync(path).size,
      gzip: gzipSize(path),
    };
  })
  .sort((a, b) => b.gzip - a.gzip);

for (const file of files) {
  console.log(
    `${file.name.padEnd(34)} raw ${(file.raw / KB).toFixed(1).padStart(7)} KB   gzip ${(file.gzip / KB).toFixed(1).padStart(6)} KB`,
  );
}
