import { useParams } from 'react-router-dom';
import { AnalysisView } from '@/components/analysis/analysis-view';

export function AnalysisPage() {
  const { analysis_id } = useParams();
  if (!analysis_id) return null;
  return <AnalysisView analysis_id={analysis_id} />;
}