import { useParams } from 'react-router-dom';
import { PaperReader } from '@/components/paper/paper-reader';

export function PaperPage() {
  const { paper_id } = useParams();
  if (!paper_id) return null;
  return <PaperReader paper_id={paper_id} />;
}