import { readFileSync } from 'node:fs';
import { resolve as resolvePath } from 'node:path';
import { describe, expect, it } from 'vitest';

const css = readFileSync(resolvePath(process.cwd(), 'src/styles/tokens.css'), 'utf8');

function block(selector: string): string {
  const match = css.match(new RegExp(`${selector} \\{([\\s\\S]*?)\\n\\}`));
  if (!match) throw new Error(`未找到 ${selector}`);
  return match[1];
}

function readVars(source: string, base?: Map<string, string>): Map<string, string> {
  const vars = new Map(base ?? []);
  for (const match of source.matchAll(/--([\w-]+):\s*([^;]+);/g)) {
    vars.set(match[1], match[2].trim());
  }
  return vars;
}

function resolveVar(name: string, vars: Map<string, string>, seen = new Set<string>()): string {
  if (seen.has(name)) throw new Error(`循环变量 --${name}`);
  seen.add(name);
  const value = vars.get(name);
  if (!value) throw new Error(`未找到 --${name}`);
  const alias = value.match(/^var\(--([\w-]+)\)$/);
  if (alias) return resolveVar(alias[1], vars, seen);
  return value;
}

function srgb(value: string): [number, number, number] {
  if (value.startsWith('#')) {
    return [1, 3, 5].map((offset) => parseInt(value.slice(offset, offset + 2), 16) / 255) as [
      number,
      number,
      number,
    ];
  }

  const match = value.match(/^oklch\(\s*([\d.]+)%\s+([\d.]+)\s+([\d.]+)/);
  if (!match) throw new Error(`不支持的色值：${value}`);
  const lightness = Number(match[1]) / 100;
  const chroma = Number(match[2]);
  const hue = (Number(match[3]) * Math.PI) / 180;
  const a = chroma * Math.cos(hue);
  const b = chroma * Math.sin(hue);

  const l_ = lightness + 0.3963377774 * a + 0.2158037573 * b;
  const m_ = lightness - 0.1055613458 * a - 0.0638541728 * b;
  const s_ = lightness - 0.0894841775 * a - 1.291485548 * b;
  const l = l_ ** 3;
  const m = m_ ** 3;
  const s = s_ ** 3;

  const linear = [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ];
  return linear.map((channel) => {
    const clamped = Math.max(0, Math.min(1, channel));
    return clamped <= 0.0031308
      ? 12.92 * clamped
      : 1.055 * clamped ** (1 / 2.4) - 0.055;
  }) as [number, number, number];
}

function luminance(rgb: [number, number, number]): number {
  const channels = rgb.map((value) =>
    value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4,
  );
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
}

function contrast(foreground: string, background: string): number {
  const [light, dark] = [luminance(srgb(foreground)), luminance(srgb(background))].sort(
    (a, b) => b - a,
  );
  return (light + 0.05) / (dark + 0.05);
}

const rootVars = readVars(block(':root'));
const darkVars = readVars(block('\\.dark'), rootVars);

const THEMES = [
  { name: '亮色', vars: rootVars },
  { name: '暗色', vars: darkVars },
];

describe('文本色对比度', () => {
  for (const theme of THEMES) {
    it(`${theme.name}主题正文与次级文字 ≥ 4.5:1`, () => {
      const background = resolveVar('bg', theme.vars);
      for (const name of ['text', 'text-secondary', 'text-muted']) {
        const foreground = resolveVar(name, theme.vars);
        expect(
          contrast(foreground, background),
          `--${name} (${foreground}) on --bg (${background})`,
        ).toBeGreaterThanOrEqual(4.5);
      }
    });
  }
});
