import { Link } from 'react-router-dom';
import { FileQuestion } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';

export function NotFoundPage() {
  return (
    <div className="mx-auto max-w-xl py-10">
      <EmptyState
        icon={FileQuestion}
        title="页面不存在"
        description="地址可能已经变更，或者这个页面还没有交付。"
        action={
          <Button asChild variant="secondary">
            <Link to="/">返回首页</Link>
          </Button>
        }
      />
    </div>
  );
}