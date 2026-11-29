import { useEffect } from 'react';
import { isDemoMode } from '@/config/env';
import { seedDemoData } from '@/lib/demo/seed';
import { useDemoMode } from '@/hooks/use-demo-mode';

export function DemoManager() {
  const demoMode = useDemoMode();

  useEffect(() => {
    const root = document.documentElement;
    if (demoMode) {
      root.dataset.fontScale = 'lg';
      if (isDemoMode) seedDemoData();
    } else {
      delete root.dataset.fontScale;
    }
  }, [demoMode]);

  return null;
}
