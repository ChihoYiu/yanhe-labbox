import { useOutletContext } from 'react-router-dom';
import type { AnalysisResult, Box, Dataset, Paper } from '@/contracts/domain';

export interface WorkspaceContextValue {
  box_id: string;
  box: Box | undefined;
  papers: Paper[] | undefined;
  datasets: Dataset[] | undefined;
  analyses: AnalysisResult[] | undefined;
  refetchAll: () => void;
}

export function useWorkspaceContext(): WorkspaceContextValue {
  return useOutletContext<WorkspaceContextValue>();
}