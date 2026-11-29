import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClientProvider } from '@tanstack/react-query';
import { RouterProvider } from 'react-router-dom';
import { DemoManager } from '@/components/layout/demo-manager';
import { AccessGate } from '@/components/layout/access-gate';
import { ThemeManager } from '@/components/layout/theme-manager';
import { isDemoMode } from '@/config/env';
import { createQueryClient } from '@/lib/query-client';
import { initSentry } from '@/lib/sentry';
import { router } from '@/router';
import '@/styles/tokens.css';

void initSentry();

if (isDemoMode) {
  document.documentElement.dataset.fontScale = 'lg';
}

const queryClient = createQueryClient();

createRoot(document.getElementById('root') as HTMLElement).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <ThemeManager>
        <DemoManager />
        <AccessGate>
          <RouterProvider router={router} />
        </AccessGate>
      </ThemeManager>
    </QueryClientProvider>
  </StrictMode>,
);