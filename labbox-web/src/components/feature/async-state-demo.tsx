import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { FileSearch } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { ErrorState } from '@/components/ui/error-state';
import { Skeleton } from '@/components/ui/skeleton';
import { StatusBadge } from '@/components/ui/status-badge';
import { cn } from '@/lib/utils';

type Scenario = 'success' | 'empty' | 'error';

const SCENARIOS: { value: Scenario; label: string }[] = [
  { value: 'success', label: '成功' },
  { value: 'empty', label: '空结果' },
  { value: 'error', label: '错误' },
];

interface DemoRow {
  id: string;
  title: string;
  meta: string;
}

const DEMO_ROWS: DemoRow[] = [
  { id: 'row-1', title: 'Pb(II) 等温吸附实验', meta: '6 行 · 5 列 · 单位已识别' },
  { id: 'row-2', title: 'Cd(II) 等温吸附实验', meta: '5 行 · 4 列 · 2 列待确认' },
  { id: 'row-3', title: 'Cu(II) 等温吸附实验', meta: '8 行 · 5 列 · 存在缺失值' },
];

function wait(ms: number): Promise<void> {
  return new Promise((resolve) => {
    window.setTimeout(resolve, ms);
  });
}

async function loadDemo(scenario: Scenario): Promise<DemoRow[]> {
  await wait(900);
  if (scenario === 'error') {
    throw new Error('远端解析服务暂时不可用（模拟 HTTP 502）。');
  }
  if (scenario === 'empty') return [];
  return DEMO_ROWS;
}

export function AsyncStateDemo() {
  const [scenario, setScenario] = useState<Scenario>('success');
  const query = useQuery({
    queryKey: ['design-system', 'async-state', scenario],
    queryFn: () => loadDemo(scenario),
    retry: false,
    staleTime: 0,
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-ink-muted">场景</span>
        {SCENARIOS.map((item) => (
          <Button
            key={item.value}
            size="sm"
            variant={scenario === item.value ? 'primary' : 'secondary'}
            aria-pressed={scenario === item.value}
            onClick={() => setScenario(item.value)}
          >
            {item.label}
          </Button>
        ))}
        <span className="ml-auto">
          {query.isPending ? (
            <StatusBadge status="pending">加载中</StatusBadge>
          ) : query.isError ? (
            <StatusBadge status="error">请求失败</StatusBadge>
          ) : (
            <StatusBadge status="success">已返回</StatusBadge>
          )}
        </span>
      </div>

      <div className="rounded-lg border border-border">
        {query.isPending ? (
          <div className="divide-y divide-border" aria-busy="true" aria-label="正在加载数据集">
            {[0, 1, 2].map((index) => (
              <div key={index} className="flex items-center gap-3 px-4 py-3.5">
                <Skeleton className="h-9 w-9 rounded-full" />
                <div className="flex-1 space-y-2">
                  <Skeleton className="h-3.5 w-2/5" />
                  <Skeleton className="h-3 w-3/5" />
                </div>
                <Skeleton className="h-3 w-16" />
              </div>
            ))}
          </div>
        ) : query.isError ? (
          <div className="p-4">
            <ErrorState
              reason={query.error instanceof Error ? query.error.message : '未知错误'}
              hint="这是演示用的本地模拟，不会发出真实请求。正式页面会附带请求 ID。"
              details={'模拟请求：GET /papers?demo=1\n模拟响应：502 Bad Gateway'}
              onRetry={() => void query.refetch()}
              retrying={query.isFetching}
            />
          </div>
        ) : query.data.length === 0 ? (
          <div className="p-4">
            <EmptyState
              icon={FileSearch}
              title="还没有数据"
              description="这个场景返回了空列表。下一步：导入论文或 CSV，或调整筛选条件后重试。"
              action={
                <Button size="sm" variant="secondary" onClick={() => setScenario('success')}>
                  载入示例数据
                </Button>
              }
            />
          </div>
        ) : (
          <ul className="divide-y divide-border">
            {query.data.map((row) => (
              <li key={row.id} className="flex items-center gap-3 px-4 py-3.5">
                <span
                  className={cn(
                    'flex h-9 w-9 items-center justify-center rounded-full border border-border',
                    'text-xs text-ink-muted nums',
                  )}
                >
                  {row.id.replace('row-', '')}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm text-ink">{row.title}</p>
                  <p className="mt-0.5 text-xs text-ink-muted">{row.meta}</p>
                </div>
                <StatusBadge status="success">就绪</StatusBadge>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}