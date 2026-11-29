import { isMockDataSource } from '@/config/env';
import { useWorkspace } from '@/stores/workspace';

/** 演示模式只在 mock 数据源下生效，避免误连真实后端。 */
export function useDemoMode(): boolean {
  const enabled = useWorkspace((state) => state.demoMode);
  return enabled && isMockDataSource;
}
