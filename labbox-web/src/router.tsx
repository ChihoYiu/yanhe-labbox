import { Suspense, lazy, type ComponentType } from 'react';
import { createBrowserRouter } from 'react-router-dom';
import { AppShell } from '@/components/layout/app-shell';
import { ContentLayout } from '@/components/layout/content-layout';
import { RouteErrorPage } from '@/components/layout/route-error-page';
import { RouteFallback } from '@/components/layout/route-fallback';
import { HomePage } from '@/pages/home-page';

const BoxWorkspacePage = lazy(() =>
  import('@/pages/box/box-workspace-page').then((module) => ({
    default: module.BoxWorkspacePage,
  })),
);
const BoxOverviewPage = lazy(() =>
  import('@/pages/box/box-overview-page').then((module) => ({
    default: module.BoxOverviewPage,
  })),
);
const PaperPage = lazy(() =>
  import('@/pages/box/paper-page').then((module) => ({
    default: module.PaperPage,
  })),
);
const DatasetPage = lazy(() =>
  import('@/pages/box/dataset-page').then((module) => ({
    default: module.DatasetPage,
  })),
);
const AnalysisPage = lazy(() =>
  import('@/pages/box/analysis-page').then((module) => ({
    default: module.AnalysisPage,
  })),
);
const NotesPage = lazy(() =>
  import('@/pages/box/notes-page').then((module) => ({
    default: module.NotesPage,
  })),
);
const ComparabilityPage = lazy(() =>
  import('@/pages/box/comparability-page').then((module) => ({
    default: module.ComparabilityPage,
  })),
);
const DebugPage = lazy(() =>
  import('@/pages/debug-page').then((module) => ({
    default: module.DebugPage,
  })),
);
const DesignSystemPage = lazy(() =>
  import('@/pages/design-system-page').then((module) => ({
    default: module.DesignSystemPage,
  })),
);
const ServicesCheckPage = lazy(() =>
  import('@/pages/services-check-page').then((module) => ({
    default: module.ServicesCheckPage,
  })),
);
const NotFoundPage = lazy(() =>
  import('@/pages/not-found-page').then((module) => ({
    default: module.NotFoundPage,
  })),
);

function lazyElement(Component: ComponentType) {
  return (
    <Suspense fallback={<RouteFallback />}>
      <Component />
    </Suspense>
  );
}

export const router = createBrowserRouter([
  {
    element: <AppShell />,
    errorElement: <RouteErrorPage />,
    children: [
      {
        element: <ContentLayout />,
        children: [
          { index: true, element: <HomePage /> },
          { path: 'design-system', element: lazyElement(DesignSystemPage) },
          { path: 'services-check', element: lazyElement(ServicesCheckPage) },
          { path: 'debug', element: lazyElement(DebugPage) },
          { path: '*', element: lazyElement(NotFoundPage) },
        ],
      },
      {
        path: 'box/:box_id',
        element: lazyElement(BoxWorkspacePage),
        children: [
          { index: true, element: lazyElement(BoxOverviewPage) },
          { path: 'paper/:paper_id', element: lazyElement(PaperPage) },
          { path: 'data/:dataset_id', element: lazyElement(DatasetPage) },
          { path: 'compare/:dataset_id', element: lazyElement(ComparabilityPage) },
          { path: 'notes', element: lazyElement(NotesPage) },
          { path: 'analysis/:analysis_id', element: lazyElement(AnalysisPage) },
        ],
      },
    ],
  },
]);
