import { useParams } from 'react-router-dom';
import { DatasetView } from '@/components/dataset/dataset-view';

export function DatasetPage() {
  const { dataset_id } = useParams();
  if (!dataset_id) return null;
  return <DatasetView dataset_id={dataset_id} />;
}