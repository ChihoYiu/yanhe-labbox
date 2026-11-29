import { useEffect, type ReactNode } from 'react';
import { useTheme } from '@/hooks/use-theme';

export function ThemeManager({ children }: { children: ReactNode }) {
  const theme = useTheme((state) => state.theme);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
  }, [theme]);

  return <>{children}</>;
}