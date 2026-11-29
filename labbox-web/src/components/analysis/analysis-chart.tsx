import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { ChartPoint, ChartSpec } from '@/contracts/domain';

const COLORS = [
  'var(--spectrum-1)',
  'var(--spectrum-2)',
  'var(--spectrum-3)',
  'var(--spectrum-4)',
  'var(--spectrum-5)',
];

function numericAxis(points: ChartPoint[]): boolean {
  return points.every(
    (point) => typeof point.x === 'number' || /^-?\d+(\.\d+)?$/.test(String(point.x)),
  );
}

function seriesData(series: ChartSpec['series'][number]): ChartPoint[] {
  return series.points.filter((point) => point.y !== null && point.y !== undefined);
}

function tooltipFormatter(value: unknown, name: unknown): [string, string] {
  return [String(value ?? '—'), String(name ?? '')];
}

function boxStats(values: number[]) {
  const sorted = [...values].sort((a, b) => a - b);
  const at = (ratio: number) => {
    const index = (sorted.length - 1) * ratio;
    const low = Math.floor(index);
    const high = Math.ceil(index);
    return sorted[low] + (sorted[high] - sorted[low]) * (index - low);
  };
  return {
    min: sorted[0],
    q1: at(0.25),
    median: at(0.5),
    q3: at(0.75),
    max: sorted[sorted.length - 1],
  };
}

function BoxPlot({ chart }: { chart: ChartSpec }) {
  const series = chart.series
    .map((item) => ({
      ...item,
      values: (item.values ?? []).filter((value): value is number => typeof value === 'number'),
    }))
    .filter((item) => item.values.length > 0);
  const all = series.flatMap((item) => item.values);
  const min = Math.min(...all);
  const max = Math.max(...all);
  const width = 680;
  const height = 300;
  const left = 64;
  const right = 24;
  const top = 20;
  const bottom = 54;
  const scale = (value: number) =>
    top + ((max - value) / (max - min || 1)) * (height - top - bottom);
  const slot = (width - left - right) / Math.max(1, series.length);
  const boxWidth = Math.min(56, slot * 0.4);

  return (
    <div className="overflow-x-auto">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-[300px] min-w-[560px] w-full"
        role="img"
        aria-label={chart.title}
      >
        {[0, 0.25, 0.5, 0.75, 1].map((ratio) => {
          const value = min + (max - min) * ratio;
          const y = scale(value);
          return (
            <g key={ratio}>
              <line x1={left} x2={width - right} y1={y} y2={y} stroke="var(--border)" strokeDasharray="3 4" />
              <text x={left - 8} y={y + 3} textAnchor="end" fontSize="10" fill="var(--ink-muted)">
                {Number(value.toFixed(2))}
              </text>
            </g>
          );
        })}
        {series.map((item, index) => {
          const stats = boxStats(item.values);
          const center = left + slot * index + slot / 2;
          const color = COLORS[index % COLORS.length];
          return (
            <g key={item.key}>
              <line x1={center} x2={center} y1={scale(stats.max)} y2={scale(stats.min)} stroke={color} strokeWidth="1.5" />
              <line x1={center - boxWidth / 3} x2={center + boxWidth / 3} y1={scale(stats.max)} y2={scale(stats.max)} stroke={color} />
              <line x1={center - boxWidth / 3} x2={center + boxWidth / 3} y1={scale(stats.min)} y2={scale(stats.min)} stroke={color} />
              <rect
                x={center - boxWidth / 2}
                y={scale(stats.q3)}
                width={boxWidth}
                height={Math.max(2, scale(stats.q1) - scale(stats.q3))}
                fill={color}
                fillOpacity="0.25"
                stroke={color}
              />
              <line
                x1={center - boxWidth / 2}
                x2={center + boxWidth / 2}
                y1={scale(stats.median)}
                y2={scale(stats.median)}
                stroke={color}
                strokeWidth="2.5"
              />
              <text x={center} y={height - 26} textAnchor="middle" fontSize="10" fill="var(--ink-secondary)">
                {item.label.length > 18 ? `${item.label.slice(0, 18)}…` : item.label}
              </text>
              <text x={center} y={height - 12} textAnchor="middle" fontSize="9" fill="var(--ink-muted)">
                n={item.values.length}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export function AnalysisChart({ chart }: { chart: ChartSpec }) {
  const withPoints = chart.series
    .map((series) => ({ ...series, points: seriesData(series) }))
    .filter((series) => series.points.length > 0);
  const withBars = chart.series.filter(
    (series) => (series.values?.length ?? 0) > 0,
  );
  const allPoints = withPoints.flatMap((series) => series.points);
  const useNumericX = allPoints.length > 0 && numericAxis(allPoints);

  if (chart.kind === 'bar' && withBars.length > 0) {
    const categorised = withBars.filter((series) => series.categories?.length);
    if (categorised.length === 0) {
      return <BoxPlot chart={chart} />;
    }
    const categories =
      categorised.find((series) => series.categories?.length)?.categories ??
      withBars.map((series) => series.label);
    const data = categories.map((category, index) => {
      const row: Record<string, string | number | null> = { category };
      categorised.forEach((series) => {
        row[series.key] = series.values?.[index] ?? null;
      });
      return row;
    });
    return (
      <div className="h-[280px] w-full" role="img" aria-label={chart.title}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 8, right: 12, bottom: 24, left: 8 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
            <XAxis dataKey="category" tick={{ fontSize: 11 }} />
            <YAxis tick={{ fontSize: 11 }} />
            <Tooltip formatter={tooltipFormatter} />
            <Legend />
            {categorised.map((series, index) => (
              <Bar
                key={series.key}
                dataKey={series.key}
                name={series.label}
                fill={COLORS[index % COLORS.length]}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    );
  }

  if (withPoints.length === 0) {
    return (
      <div className="border border-border bg-bg px-4 py-6 text-center">
        <p className="text-sm text-ink-secondary">这条图表没有可绘制的坐标数据。</p>
        <p className="mt-1 text-xs text-ink-muted">
          统计指标仍然有效；可以回到数据集检查变量映射或图表字段。
        </p>
      </div>
    );
  }

  if (chart.kind === 'line') {
    return (
      <div className="h-[280px] w-full" role="img" aria-label={chart.title}>
        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart margin={{ top: 8, right: 12, bottom: 24, left: 8 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
            <XAxis
              dataKey="x"
              type={useNumericX ? 'number' : 'category'}
              tick={{ fontSize: 11 }}
              label={{ value: chart.x_label, position: 'insideBottom', offset: -8 }}
            />
            <YAxis
              dataKey="y"
              tick={{ fontSize: 11 }}
              label={{ value: chart.y_label, angle: -90, position: 'insideLeft' }}
            />
            <Tooltip formatter={tooltipFormatter} />
            <Legend />
            {withPoints.map((series, index) => (
              <Scatter
                key={series.key}
                data={series.points}
                name={series.label}
                fill={COLORS[index % COLORS.length]}
                line
                lineType="fitting"
              />
            ))}
          </ScatterChart>
        </ResponsiveContainer>
      </div>
    );
  }

  return (
    <div className="h-[280px] w-full" role="img" aria-label={chart.title}>
      <ResponsiveContainer width="100%" height="100%">
        <ScatterChart margin={{ top: 8, right: 12, bottom: 24, left: 8 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
          <XAxis
            dataKey="x"
            type={useNumericX ? 'number' : 'category'}
            tick={{ fontSize: 11 }}
            label={{ value: chart.x_label, position: 'insideBottom', offset: -8 }}
          />
          <YAxis
            dataKey="y"
            tick={{ fontSize: 11 }}
            label={{ value: chart.y_label, angle: -90, position: 'insideLeft' }}
          />
          <Tooltip formatter={tooltipFormatter} />
          <Legend />
          {withPoints.map((series, index) => (
            <Scatter
              key={series.key}
              data={series.points}
              name={series.label}
              fill={COLORS[index % COLORS.length]}
            />
          ))}
        </ScatterChart>
      </ResponsiveContainer>
    </div>
  );
}
