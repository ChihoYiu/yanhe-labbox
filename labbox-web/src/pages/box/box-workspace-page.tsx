import { useCallback, useEffect, useMemo } from 'react';
import { Link, Outlet, useLocation, useParams } from 'react-router-dom';
import { useQueries, useQuery, useQueryClient } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import { services } from '@/services';
import { unwrap } from '@/lib/errors';
import { setActiveBoxId } from '@/lib/api';
import { EASE_STANDARD } from '@/lib/motion';
import { useWorkspace } from '@/stores/workspace';
import { ResourceTree } from '@/components/workspace/resource-tree';
import { WorkspaceTabs } from '@/components/workspace/workspace-tabs';
import { AgentPanel } from '@/components/workspace/agent-panel';
import { Button } from '@/components/ui/button';
import { ErrorState } from '@/components/ui/error-state';
import type { WorkspaceContextValue } from './workspace-context';

export function BoxWorkspacePage() {
  const params = useParams();
  const box_id = params.box_id ?? '';
  const { pathname } = useLocation();
  const queryClient = useQueryClient();

  const select = useWorkspace((state) => state.select);
  const openTab = useWorkspace((state) => state.openTab);
  const enterBox = useWorkspace((state) => state.enterBox);
  const markBoxOpened = useWorkspace((state) => state.markBoxOpened);
  const setTreeDrawerOpen = useWorkspace((state) => state.setTreeDrawerOpen);
  const { paper_id, dataset_id, analysis_id } = params;

  useEffect(() => {
    enterBox(box_id);
  }, [box_id, enterBox]);

  useEffect(() => {
    setActiveBoxId(box_id);
    return () => setActiveBoxId(null);
  }, [box_id]);

  const boxQuery = useQuery({
    queryKey: ['box', box_id],
    queryFn: ({ signal }) => services.boxes.getBox(box_id, { signal }).then(unwrap),
    enabled: Boolean(box_id),
  });

  const papersQuery = useQuery({
    queryKey: ['papers', box_id],
    queryFn: ({ signal }) => services.papers.listPapers(box_id, { signal }).then(unwrap),
    enabled: Boolean(box_id),
    refetchInterval: (current) => {
      const list = current.state.data;
      return list?.some(
        (paper) => paper.processing_status === 'queued' || paper.processing_status === 'processing',
      )
        ? 1800
        : false;
    },
  });

  const datasetsQuery = useQuery({
    queryKey: ['datasets', box_id],
    queryFn: ({ signal }) => services.datasets.listDatasets(box_id, { signal }).then(unwrap),
    enabled: Boolean(box_id),
    refetchInterval: (current) => {
      const list = current.state.data;
      return list?.some((dataset) => dataset.processing_status === 'queued' || dataset.processing_status === 'processing') ? 1800 : false;
    },
  });

  const analysesQuery = useQuery({
    queryKey: ['analyses', box_id],
    queryFn: ({ signal }) => services.analyses.listAnalyses(box_id, { signal }).then(unwrap),
    enabled: Boolean(box_id),
  });

  const datasets = datasetsQuery.data;
  const mappingQueries = useQueries({
    queries: (datasets ?? []).map((dataset) => ({
      queryKey: ['mappings', dataset.id],
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        services.datasets
          .listVariableMappings(dataset.id, { signal })
          .then(unwrap),
      enabled: Boolean(box_id) && dataset.processing_status === 'completed',
    })),
  });
  const reviewDatasetIds = new Set<string>();
  (datasets ?? []).forEach((dataset, index) => {
    const mappings = mappingQueries[index]?.data;
    if (mappings?.some((mapping) => mapping.review_status !== 'confirmed')) {
      reviewDatasetIds.add(dataset.id);
    }
  });

  const box = boxQuery.data;
  const papers = papersQuery.data;
  const analyses = analysesQuery.data;

  const listError =
    papersQuery.error ?? datasetsQuery.error ?? analysesQuery.error ?? undefined;
  const boxError = boxQuery.error;
  const isLoading =
    boxQuery.isPending ||
    papersQuery.isPending ||
    datasetsQuery.isPending ||
    analysesQuery.isPending;

  const refetchAll = useCallback(() => {
    void boxQuery.refetch();
    void papersQuery.refetch();
    void datasetsQuery.refetch();
    void analysesQuery.refetch();
  }, [analysesQuery, boxQuery, datasetsQuery, papersQuery]);

  useEffect(() => {
    setTreeDrawerOpen(false);
  }, [pathname, setTreeDrawerOpen]);

  const boxLoaded = Boolean(box);
  useEffect(() => {
    if (boxLoaded) markBoxOpened(box_id);
  }, [box_id, boxLoaded, markBoxOpened]);

  useEffect(() => {
    if (!box_id) return;
    if (paper_id) select({ box_id, kind: 'paper', id: paper_id });
    else if (dataset_id) select({ box_id, kind: 'dataset', id: dataset_id });
    else if (analysis_id) select({ box_id, kind: 'analysis', id: analysis_id });
    else select({ box_id, kind: 'box', id: box_id });
  }, [analysis_id, box_id, dataset_id, paper_id, select]);

  useEffect(() => {
    if (!box_id) return;
    // 可比性检查是数据集的子流程，不应再生成一个同名数据集标签。
    if (pathname.includes('/compare/')) return;
    if (paper_id) {
      const paper = papers?.find((item) => item.id === paper_id);
      openTab(box_id, {
        path: pathname,
        kind: 'paper',
        id: paper_id,
        title: paper?.title ?? '论文',
      });
    } else if (dataset_id) {
      const dataset = datasets?.find((item) => item.id === dataset_id);
      openTab(box_id, {
        path: pathname,
        kind: 'dataset',
        id: dataset_id,
        title: dataset?.file_name ?? '数据集',
      });
    } else if (analysis_id) {
      const analysis = analyses?.find((item) => item.id === analysis_id);
      openTab(box_id, {
        path: pathname,
        kind: 'analysis',
        id: analysis_id,
        title: analysis?.title ?? '分析结果',
      });
    }
  }, [analyses, analysis_id, box_id, dataset_id, datasets, paper_id, pathname, papers, openTab]);

  useEffect(() => {
    if (!box_id) return;
    return () => {
      void queryClient.cancelQueries({ queryKey: ['box', box_id] });
      void queryClient.cancelQueries({ queryKey: ['papers', box_id] });
      void queryClient.cancelQueries({ queryKey: ['datasets', box_id] });
      void queryClient.cancelQueries({ queryKey: ['analyses', box_id] });
    };
  }, [box_id, queryClient]);

  const context = useMemo<WorkspaceContextValue>(
    () => ({ box_id, box, papers, datasets, analyses, refetchAll }),
    [analyses, box, box_id, datasets, papers, refetchAll],
  );

  return (
    <div className="relative flex h-full min-h-0">
      <ResourceTree
        box_id={box_id}
        papers={papers}
        datasets={datasets}
        analyses={analyses}
        reviewDatasetIds={reviewDatasetIds}
        isLoading={isLoading}
        error={listError ?? boxError}
        onRetry={refetchAll}
      />

      <section className="flex min-w-0 flex-1 flex-col lg:min-w-[480px]">
        <WorkspaceTabs
          box_id={box_id}
          papers={papers}
          datasets={datasets}
          reviewDatasetIds={reviewDatasetIds}
        />

        <div className="min-h-0 flex-1 overflow-y-auto">
          {boxError ? (
            <div className="mx-auto max-w-xl p-6">
              <ErrorState
                title="盒子打不开"
                reason={
                  boxError instanceof Error ? boxError.message : '未能读取课题盒子。'
                }
                hint="可能是盒子不存在，或地址里的 ID 有误。可以返回首页重新选择。"
                onRetry={refetchAll}
                retrying={boxQuery.isFetching}
              />
              <Button asChild variant="secondary" size="sm" className="mt-4">
                <Link to="/">返回首页</Link>
              </Button>
            </div>
          ) : (
            <motion.div
              key={pathname}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.12, ease: EASE_STANDARD }}
              className="min-h-full"
            >
              <Outlet context={context} />
            </motion.div>
          )}
        </div>
      </section>

      <AgentPanel />
    </div>
  );
}